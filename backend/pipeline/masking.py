"""Apply OCR masks without changing page dimensions or the original image."""
import math

from backend.domain.ocr_masks import PageMask


def inclusion_box(rect, width: int, height: int):
    """Round an inclusion inward to a half-open raster rectangle."""
    return (math.ceil(rect.x0 * width), math.ceil(rect.y0 * height),
            math.floor(rect.x1 * width), math.floor(rect.y1 * height))


def apply_ocr_mask(image, mask: PageMask):
    """Return a white-backed RGB working copy, retaining only allowed source pixels.

    Inclusion rounds inward and exclusion rounds outward so partly covered pixels
    cannot reintroduce excluded text. Coordinates refer to the rasterized PDF's
    displayed orientation, including its PDF rotation and crop box.
    """
    from PIL import Image

    if not mask.include and not mask.exclude:
        return image.copy()
    source = image.convert("RGB")
    width, height = source.size
    if not mask.include:
        working = source.copy()
    else:
        working = Image.new("RGB", source.size, "white")
        for rect in mask.include:
            box = inclusion_box(rect, width, height)
            if box[2] > box[0] and box[3] > box[1]:
                working.paste(source.crop(box), box[:2])

    for rect in mask.exclude:
        box = (math.floor(rect.x0 * width), math.floor(rect.y0 * height),
               math.ceil(rect.x1 * width), math.ceil(rect.y1 * height))
        working.paste("white", box)
    return working


def iter_ocr_regions(image, mask: PageMask):
    """Yield crops, page offsets, and one-based region numbers in reading order.

    Earlier regions own overlapping pixels, preventing duplicate recognition.
    Exclusions stay white even where multiple inclusion rectangles overlap.
    Without explicit regions, retain ordinary full-page segmentation.
    """
    remaining = apply_ocr_mask(image, mask)
    if not mask.include:
        yield remaining, 0, 0, None
        return
    for region_index, rect in enumerate(mask.include, start=1):
        box = inclusion_box(rect, *image.size)
        if box[2] <= box[0] or box[3] <= box[1]:
            continue
        crop = remaining.crop(box)
        remaining.paste("white", box)
        yield crop, box[0], box[1], region_index
