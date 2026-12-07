"""Validate model geometry and isolate Kraken's line-extraction failures."""
from dataclasses import replace
from math import fsum, hypot, isfinite


class InvalidLineGeometry(ValueError):
    """An unusable model detection, rather than an inference or programming failure."""


_GEOMETRY_ERRORS = {
    "No boundary given for line",
    "Baseline length below minimum 5px",
    "Line polygon outside of image bounds",
    "Baseline outside of image bounds",
}


def _clipped_points(raw, name, minimum, box):
    """Read finite point pairs and clip them to the actual unpadded source area."""
    if raw is None:
        raise InvalidLineGeometry(f"Missing {name}")
    try:
        points = []
        for point in raw:
            if len(point) != 2:
                raise InvalidLineGeometry(f"Malformed {name} point")
            x, y = float(point[0]), float(point[1])
            if not isfinite(x) or not isfinite(y):
                raise InvalidLineGeometry(f"Non-finite {name} coordinates")
            clipped = (max(box[0], min(box[2] - 1, x)), max(box[1], min(box[3] - 1, y)))
            if not points or clipped != points[-1]:
                points.append(clipped)
    except (TypeError, ValueError, OverflowError) as exc:
        if isinstance(exc, InvalidLineGeometry):
            raise
        raise InvalidLineGeometry(f"Malformed {name} coordinates") from exc
    if len(points) < minimum:
        raise InvalidLineGeometry(f"{name.capitalize()} has fewer than {minimum} distinct consecutive points")
    return points


def prepare_line(line, content_box):
    """Produce extraction-safe geometry, preserving all other Kraken line metadata.

    Kraken requires a baseline of at least five pixels and an in-frame polygon.
    Clipping also prevents padding-only detections from escaping the user's ROI.
    """
    if hasattr(line, "baseline"):
        baseline = _clipped_points(line.baseline, "baseline", 2, content_box)
        length = fsum(hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(baseline, baseline[1:]))
        if length < 5:
            raise InvalidLineGeometry("Baseline length below minimum 5px")
        boundary = _clipped_points(line.boundary, "boundary", 3, content_box)
        area_twice = fsum(a[0] * b[1] - b[0] * a[1] for a, b in zip(boundary, boundary[1:] + boundary[:1]))
        if len(set(boundary)) < 3 or abs(area_twice) == 0:
            raise InvalidLineGeometry("Boundary has no polygonal area")
        return replace(line, baseline=baseline, boundary=boundary)
    if hasattr(line, "bbox"):
        box = line.bbox
        try:
            if box is None or len(box) != 4 or not all(isfinite(float(value)) for value in box):
                raise InvalidLineGeometry("Malformed bounding box")
            points = _clipped_points([(box[0], box[1]), (box[2], box[3])], "bounding box", 2, content_box)
        except (TypeError, ValueError, OverflowError) as exc:
            raise InvalidLineGeometry("Malformed bounding box") from exc
        if points[1][0] <= points[0][0] or points[1][1] <= points[0][1]:
            raise InvalidLineGeometry("Bounding box has no area")
        return replace(line, bbox=(*points[0], *points[1]))
    raise TypeError(f"Unsupported Kraken line type: {type(line).__name__}")


def extract_valid_lines(image, segmentation, *, content_box, extractor, strict, context, on_skip):
    """Extract one detection at a time so a bad line cannot discard later lines.

    Only recognized geometry errors are recoverable. Inference failures and
    unexpected extractor exceptions still fail the job. Strict mode raises with
    page/region context instead of skipping.
    """
    for line in segmentation.lines or []:
        try:
            prepared = prepare_line(line, content_box)
            single = replace(segmentation, lines=[prepared], line_orders=[])
            try:
                crops = list(extractor(image, single))
            except ValueError as exc:
                if str(exc) not in _GEOMETRY_ERRORS:
                    raise
                raise InvalidLineGeometry(str(exc)) from exc
            if not crops:
                raise InvalidLineGeometry("Extractor returned no line image")
            if len(crops) != 1:
                raise RuntimeError("Kraken returned multiple crops for a single detection")
            crop, metadata = crops[0]
            if crop.width <= 0 or crop.height <= 0:
                raise InvalidLineGeometry("Extractor returned an empty line image")
        except InvalidLineGeometry as exc:
            if strict:
                raise InvalidLineGeometry(f"{context}, line {getattr(line, 'id', '?')}: {exc}") from exc
            on_skip(line, str(exc))
            continue
        yield crop, metadata
