"""Mask geometry, validation, raster orientation, and worker serialization."""
from pathlib import Path

import fitz
from PIL import Image
from pydantic import ValidationError
import pytest

from backend.api.schemas import OcrJobStartRequest
from backend.domain.ocr_masks import MaskRectangle, OcrMasks, PageMask
from backend.domain.project import Project
from backend.domain.project_config import ProjectConfig
from backend.pipeline.masking import apply_ocr_mask, iter_ocr_regions
from backend.pipeline.prepare import prepare_pages
from backend.workers.protocol import decode, encode


def test_shared_mask_and_complete_page_overrides_survive_worker_transport():
    payload = OcrJobStartRequest.model_validate({"upload_id": "test", "config": {"page_masks": {
        "default_mask": {"exclude": [{"x0": 0, "y0": 0, "x1": 1, "y1": .1}]},
        "pages": {"2": {}},
    }}})
    config = ProjectConfig()
    config.ingestion.page_masks = payload.config.page_masks
    restored = ProjectConfig.model_validate(decode(encode({"version": 1, "config": config.model_dump()}))["config"])
    masks = restored.ingestion.page_masks
    assert len(masks.for_page(0).exclude) == 1
    assert masks.for_page(1) == PageMask()
    assert len(masks.for_page(2).exclude) == 1


@pytest.mark.parametrize("rect", [
    {"x0": -.1, "y0": 0, "x1": 1, "y1": 1},
    {"x0": 0, "y0": 0, "x1": 1.1, "y1": 1},
    {"x0": .5, "y0": 0, "x1": .5, "y1": 1},
    {"x0": .9, "y0": 0, "x1": .1, "y1": 1},
    {"x0": 0, "y0": 0, "x1": float("nan"), "y1": 1},
])
def test_invalid_geometry_is_rejected(rect):
    with pytest.raises(ValidationError):
        MaskRectangle.model_validate(rect)


@pytest.mark.parametrize("key", ["0", "-1", "one", "1.5"])
def test_page_overrides_use_one_based_source_numbers(key):
    with pytest.raises(ValidationError):
        OcrMasks.model_validate({"pages": {key: {}}})


@pytest.mark.parametrize("size", [(100, 200), (200, 400)])
def test_include_then_exclude_keeps_dimensions_and_original_pixels(size):
    image = Image.new("RGB", size, "black")
    mask = PageMask.model_validate({
        "include": {"x0": .1, "y0": .1, "x1": .9, "y1": .9},
        "exclude": [{"x0": .4, "y0": 0, "x1": .6, "y1": 1}],
    })
    result = apply_ocr_mask(image, mask)
    w, h = size
    assert result.size == size
    assert result.getpixel((int(w * .2), int(h * .5))) == (0, 0, 0)
    assert result.getpixel((int(w * .5), int(h * .5))) == (255, 255, 255)
    assert result.getpixel((0, 0)) == (255, 255, 255)
    assert image.getpixel((0, 0)) == (0, 0, 0)


def test_rounding_and_edges_do_not_reintroduce_excluded_pixels():
    image = Image.new("L", (11, 11), 0)
    mask = PageMask.model_validate({
        "include": {"x0": .1, "y0": .1, "x1": 1, "y1": 1},
        "exclude": [{"x0": .5, "y0": 0, "x1": 1, "y1": 1}],
    })
    result = apply_ocr_mask(image, mask)
    assert result.getpixel((1, 2)) == (255, 255, 255)
    assert result.getpixel((2, 2)) == (0, 0, 0)
    assert result.getpixel((4, 2)) == (0, 0, 0)
    assert result.getpixel((5, 2)) == (255, 255, 255)
    assert result.getpixel((10, 10)) == (255, 255, 255)


def test_no_mask_preserves_grayscale_mode_and_returns_independent_copy():
    image = Image.new("L", (10, 10), 42)
    result = apply_ocr_mask(image, PageMask())
    assert result.mode == "L" and result.tobytes() == image.tobytes()
    result.putpixel((0, 0), 0)
    assert image.getpixel((0, 0)) == 42


def test_legacy_single_region_is_migrated_to_an_ordered_list():
    rect = {"x0": .1, "y0": .1, "x1": .9, "y1": .9}
    assert PageMask.model_validate({"include": rect}).model_dump()["include"] == [rect]
    assert PageMask.model_validate({"include": None}).include == []


def test_multiple_regions_keep_their_union_and_do_not_restore_exclusions():
    image = Image.new("RGB", (100, 100), "black")
    mask = PageMask.model_validate({"include": [
        {"x0": 0, "y0": 0, "x1": .6, "y1": 1},
        {"x0": .4, "y0": 0, "x1": 1, "y1": .6},
    ], "exclude": [{"x0": .45, "y0": 0, "x1": .55, "y1": 1}]})
    merged = apply_ocr_mask(image, mask)
    assert merged.getpixel((20, 80)) == (0, 0, 0)
    assert merged.getpixel((80, 20)) == (0, 0, 0)
    assert merged.getpixel((80, 80)) == (255, 255, 255)
    assert merged.getpixel((50, 20)) == (255, 255, 255)
    regions = list(iter_ocr_regions(image, mask))
    assert [item[1:] for item in regions] == [(0, 0, 1), (40, 0, 2)]
    assert regions[1][0].getpixel((5, 20)) == (255, 255, 255)  # overlap belongs to region 1
    assert regions[1][0].getpixel((40, 20)) == (0, 0, 0)
    assert image.getpixel((50, 20)) == (0, 0, 0)


@pytest.mark.parametrize("dpi", [72, 144])
def test_masks_use_displayed_pdf_rotation_and_crop_box(tmp_path: Path, dpi):
    path = tmp_path / "rotated.pdf"
    with fitz.open() as doc:
        page = doc.new_page(width=200, height=300)
        page.draw_rect(page.rect, color=None, fill=(0, 0, 0))
        page.set_cropbox(fitz.Rect(20, 30, 180, 270))
        page.set_rotation(90)
        doc.save(path)
    config = ProjectConfig(temp_dir=str(tmp_path / "pages"))
    config.ingestion.dpi = dpi
    config.ingestion.page_masks = OcrMasks.model_validate({"default_mask": {
        "exclude": [{"x0": 0, "y0": 0, "x1": .5, "y1": 1}],
    }})
    project = Project(id="test", name="Test", source_path=str(path), config=config)
    page = prepare_pages(project, config)[0]
    assert (page.width, page.height) == (240 * dpi // 72, 160 * dpi // 72)
    with Image.open(page.image_path) as original:
        result = apply_ocr_mask(original, config.ingestion.page_masks.for_page(0))
        assert result.getpixel((page.width // 4, page.height // 2)) == (255, 255, 255)
        assert result.getpixel((3 * page.width // 4, page.height // 2)) == (0, 0, 0)
        assert original.getpixel((page.width // 4, page.height // 2)) == (0, 0, 0)


def test_nonexistent_page_override_is_rejected_before_rasterization(tmp_path):
    path = tmp_path / "one.pdf"
    with fitz.open() as doc:
        doc.new_page()
        doc.save(path)
    config = ProjectConfig(temp_dir=str(tmp_path / "pages"))
    config.ingestion.page_masks = OcrMasks.model_validate({"pages": {"2": {}}})
    project = Project(id="test", name="Test", source_path=str(path), config=config)
    with pytest.raises(ValueError, match="outside this PDF"):
        prepare_pages(project, config)
