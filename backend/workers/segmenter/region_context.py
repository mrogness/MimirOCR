"""Preserve detail in short OCR regions while bounding fixed-axis model inputs."""
from math import ceil


MAX_REGION_MODEL_PIXELS = 4_000_000


def region_canvas_size(region_size, page_size, model, padding):
    """Bound crop magnification without changing model weights or input specifications.

    Kraken resizes to the dimensions in each segmentation model's input spec.
    The default BLLA model fixes height at 1800 and leaves width proportional.
    Pad a short region up to the smaller of the page extent and model extent,
    rather than always retaining a tall source page's height. This keeps native
    detail in newspaper paragraphs and prevents magnifying short headings.
    Additional context limits the resized image to four million pixels for
    single-fixed-axis models. Unknown, two-fixed-axis, or mixed-axis models
    retain the previous page-context behavior instead of assuming their resize.
    """
    heights, widths = [], []
    models = getattr(model, "seg_models", None)
    fallback = False
    if not models:
        fallback = True
    else:
        for net in models:
            spec = getattr(net, "input", None)
            if not isinstance(spec, (tuple, list)) or len(spec) != 4:
                fallback = True
                break
            _, _, height, width = spec
            if not isinstance(height, int) or not isinstance(width, int):
                fallback = True
                break
            if height > 0:
                heights.append(height)
            if width > 0:
                widths.append(width)

    if fallback or (heights and widths):
        return max(region_size[0], page_size[0]) + 2 * padding, max(region_size[1], page_size[1]) + 2 * padding

    width, height = region_size[0] + 2 * padding, region_size[1] + 2 * padding
    if heights:
        target = max(heights)
        height = max(height, min(page_size[1] + 2 * padding, target),
                     ceil(width * target * target / MAX_REGION_MODEL_PIXELS))
    elif widths:
        target = max(widths)
        width = max(width, min(page_size[0] + 2 * padding, target),
                    ceil(height * target * target / MAX_REGION_MODEL_PIXELS))
    return width, height


def add_region_context(image, page_size, model, padding):
    """Place a crop at a stable offset on white context, preserving original pixels.

    Extra space extends right/down. Existing crop-local geometry still needs
    only the constant padding offset; the extraction box excludes all context.
    """
    from PIL import Image

    size = region_canvas_size(image.size, page_size, model, padding)
    canvas = Image.new(image.mode, size, "white")
    canvas.paste(image, (padding, padding))
    return canvas
