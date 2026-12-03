"""Apply OCR masks without changing page dimensions or the original image."""
import math

from backend.domain.ocr_masks import PageMask


def apply_ocr_mask(image, mask: PageMask):
    """Return a white-backed RGB working copy, retaining only allowed source pixels.

    Inclusion rounds inward and exclusion rounds outward so partly covered pixels
    cannot reintroduce excluded text. Coordinates refer to the rasterized PDF's
    displayed orientation, including its PDF rotation and crop box.
    """
    from PIL import Image

    if mask.include is None and not mask.exclude:
        return image.copy()
    source = image.convert("RGB")
    width, height = source.size
    if mask.include is None:
        working = source.copy()
    else:
        rect = mask.include
        box = (math.ceil(rect.x0 * width), math.ceil(rect.y0 * height),
               math.floor(rect.x1 * width), math.floor(rect.y1 * height))
        working = Image.new("RGB", source.size, "white")
        if box[2] > box[0] and box[3] > box[1]:
            working.paste(source.crop(box), box[:2])

    for rect in mask.exclude:
        box = (math.floor(rect.x0 * width), math.floor(rect.y0 * height),
               math.ceil(rect.x1 * width), math.ceil(rect.y1 * height))
        working.paste("white", box)
    return working
