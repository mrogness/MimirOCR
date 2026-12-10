"""Load Kraken segmentation and write binarized line crops."""
from __future__ import annotations

from dataclasses import asdict, fields, replace
import logging
import os
from time import perf_counter
from typing import Any, Iterable, TYPE_CHECKING

from backend.domain.line import Line
from backend.domain.page import Page
from backend.domain.project_config import ProjectConfig
from backend.pipeline.masking import iter_ocr_regions
from backend.workers.segmenter.reading_order import _bbox_from_meta, _sort_lines_within_regions
from backend.workers.segmenter.extraction import extract_valid_lines
from backend.workers.segmenter.region_context import add_region_context

logger = logging.getLogger(__name__)
REGION_PADDING = 16

if TYPE_CHECKING:
    from kraken.containers import Segmentation
    from kraken.tasks import SegmentationTaskModel


def create_segmenter():
    """Load Kraken 7's default model, or an explicit model, once per worker."""
    from kraken.tasks import SegmentationTaskModel

    return SegmentationTaskModel.load_model(os.getenv("MIMIR_SEGMENTER_MODEL") or None)


def _ordered_segmentation(seg: Segmentation, strict: bool) -> Segmentation:
    """Choose one line order before extracting crops; retain Kraken line objects."""
    if not seg.lines:
        return seg

    if strict:
        # Reuse the existing geometry heuristic without feeding dictionaries to
        # Kraken 7's extractor or discarding dataclass metadata.
        by_id = {line.id: line for line in seg.lines}
        lines = [by_id[line["id"]] for line in _sort_lines_within_regions(asdict(seg))]
    elif seg.line_orders:
        # The task API appends learned reading orders without reordering lines.
        # Prefer the latest order produced by the loaded model collection.
        order = seg.line_orders[-1]
        if sorted(order) != list(range(len(seg.lines))):
            raise ValueError("Kraken reading order must contain every line exactly once")
        lines = [seg.lines[index] for index in order]
    else:
        return seg

    # Alternative indices refer to the original list and are now obsolete.
    return replace(seg, lines=lines, line_orders=[])


def segment(page: Page, config: ProjectConfig, model: SegmentationTaskModel) -> Page:
    """Segment a page with the worker-owned BLLA model and save its line crops."""
    # Keep heavyweight OCR/segmentation dependencies lazy so helper-only imports
    # in lightweight test and docs environments do not require PIL/Kraken.
    from PIL import Image, ImageOps
    from kraken.configs import SegmentationInferenceConfig
    from kraken.containers import Segmentation
    from kraken.ketos.util import to_ptl_device
    from kraken.lib.segmentation import extract_polygons

    mask = config.ingestion.page_masks.for_page(page.page_number)
    with Image.open(page.image_path) as source:
        source_image = source.copy()

    # Kraken 7 uses Lightning accelerator/device settings, not a torch device
    # string. Its CLI helper also handles MPS and indexed CUDA devices.
    device = "cuda:0" if config.device == "cuda" else config.device
    accelerator, devices = to_ptl_device(device)
    inference = SegmentationInferenceConfig(
        accelerator=accelerator,
        device=devices,
        num_threads=int(os.getenv("MIMIR_SEGMENTATION_THREADS", "1")),
        raise_on_error=config.segmentation.seg_raises_error,
    )

    skipped_lines = []
    region_timings = []

    def polygons():
        """Yield validated line crops from each explicit text region in reading order."""
        # Isolate explicit regions before detection, so a line cannot bridge
        # newspaper columns. Translate geometry back for full-page review.
        for image, dx, dy, region_index in iter_ocr_regions(source_image, mask):
            if (mask.include or mask.exclude) and image.convert("L").getextrema() == (255, 255):
                continue
            # Keep short regions near native detail rather than shrinking them
            # with a tall page's full-height context. Bound model input size so
            # shallow headings cannot trigger excessive magnification/work.
            # White context is excluded from line extraction below.
            width, height = image.size
            padding = REGION_PADDING if region_index is not None else 0
            if padding:
                image = add_region_context(image, source_image.size, model, padding)
            content_box = (padding, padding, padding + width, padding + height)
            context = f"Page {page.page_number + 1}, region {region_index or 'full page'}"
            logger.info("%s: starting prediction; crop=%sx%s canvas=%sx%s", context, width, height, *image.size)
            started = perf_counter()
            seg = model.predict(im=image, config=inference)
            inference_seconds = perf_counter() - started
            if not isinstance(seg, Segmentation):
                raise TypeError(f"Kraken 7 must return Segmentation, got: {type(seg).__name__}")
            seg = _ordered_segmentation(seg, config.segmentation.strict_top_to_bottom)
            inv_img = ImageOps.invert(image.convert("L"))
            logger.info("%s: prediction finished in %.2fs; %d detections", context, inference_seconds, len(seg.lines))
            extraction_started = perf_counter()
            extracted_lines = 0

            def on_skip(line, reason):
                """Record and log an invalid detection without discarding later lines."""
                detail = {"region": region_index, "line_id": str(getattr(line, "id", "?")), "reason": reason}
                skipped_lines.append(detail)
                logger.warning("%s: skipping invalid detection %s: %s", context, detail["line_id"], reason)

            for line_img, meta in extract_valid_lines(
                inv_img, seg, content_box=content_box, extractor=extract_polygons,
                strict=config.segmentation.seg_raises_error, context=context, on_skip=on_skip,
            ):
                extracted_lines += 1
                yield line_img, _translate_line(meta, dx - padding, dy - padding), region_index
            extraction_seconds = perf_counter() - extraction_started
            region_timings.append({
                "region": region_index,
                "crop_size": [width, height],
                "canvas_size": list(image.size),
                "inference_seconds": round(inference_seconds, 3),
                "extraction_seconds": round(extraction_seconds, 3),
                "line_count": extracted_lines,
            })
            logger.info("%s: extracted %d lines in %.2fs", context, extracted_lines, extraction_seconds)

    lines_dir = os.path.join(config.temp_dir, "lines", page.id)
    os.makedirs(lines_dir, exist_ok=True)

    # Preserve the line-level input preprocessing used by the Calamari model.
    threshold = config.ingestion.binarization_threshold
    page.lines = _save_and_binarize_segmented_lines(polygons(), page.id, lines_dir, threshold)

    page.metadata["segmentation"] = {
        "line_count": len(page.lines),
        "lines_dir": lines_dir,
        "text_region_count": len(mask.include),
        "skipped_line_count": len(skipped_lines),
        "skipped_lines": skipped_lines,
        "region_timings": region_timings,
    }
    return page


def _translate_line(meta, dx: int, dy: int):
    """Keep Kraken dataclasses while moving crop-local line geometry to page pixels."""
    if not dx and not dy:
        return meta
    names = {field.name for field in fields(meta)}
    changes = {}
    for name in ("baseline", "boundary"):
        points = getattr(meta, name, None)
        if name in names and points:
            changes[name] = [(x + dx, y + dy) for x, y in points]
    bbox = getattr(meta, "bbox", None)
    if "bbox" in names and bbox:
        changes["bbox"] = (bbox[0] + dx, bbox[1] + dy, bbox[2] + dx, bbox[3] + dy)
    return replace(meta, **changes)


def _save_and_binarize_segmented_lines(polygons: Iterable[Any], page_id: str, lines_dir: str, threshold: int) -> list[Line]:
    """Save extracted line images as thresholded PNG crops and build ordered domain Line
    records.

    Restore black-on-white polarity, preserve Kraken metadata with a one-based source-order
    index, and fall back to crop dimensions when metadata omits the bounding box.
    Items optionally carry an explicit text-region number after their image/metadata pair.
    """
    from PIL import ImageOps

    lines: list[Line] = []
    for idx, item in enumerate(polygons, start=1):
        line_img, meta = item[:2]
        filename = f"{idx:06d}.png"
        line_path = os.path.join(lines_dir, filename)

        # Re-invert to recover normal polarity (black text on white background)
        line_img = ImageOps.invert(line_img.convert("L"))

        # LINE-LEVEL BINARIZATION HAPPENS HERE
        # This keeps the Fraktur text sharp, isolated from global page noise!
        binary_line = line_img.point(lambda p: 255 if p > threshold else 0, mode="1")
        binary_line.save(line_path)

        baseline_info = asdict(meta)
        baseline_info["source_order"] = idx
        if len(item) > 2 and item[2] is not None:
            baseline_info["text_region"] = item[2]

        bbox = _bbox_from_meta(meta)
        if bbox is None:
            # Fallback keeps pipeline robust when upstream metadata omits geometry.
            bbox = {
                "x_min": 0,
                "y_min": 0,
                "x_max": int(line_img.width),
                "y_max": int(line_img.height),
            }

        lines.append(
            Line(
                id=f"{page_id}_line_{idx}",
                bbox=bbox,
                image_path=line_path,
                baseline_info=baseline_info,
            )
        )
    return lines
