"""Keep explicit OCR regions at the same detection scale as their source page."""


def region_canvas_size(region_size, page_size, model, padding):
    """Bound crop magnification without changing model weights or input specifications.

    Kraken resizes to the dimensions in each segmentation model's input spec.
    The default BLLA model fixes height at 1800 and leaves width proportional.
    A short heading crop would otherwise be enlarged to page height, potentially
    creating a very wide tensor. Retain the source page's extent on each fixed
    axis, using white context. Variable axes can stay cropped for efficiency.
    Unknown/custom models conservatively receive a full-page context canvas.
    """
    fixed_width = fixed_height = False
    models = getattr(model, "seg_models", None)
    if not models:
        fixed_width = fixed_height = True
    else:
        for net in models:
            spec = getattr(net, "input", None)
            if not isinstance(spec, (tuple, list)) or len(spec) != 4:
                fixed_width = fixed_height = True
                break
            _, _, height, width = spec
            if not isinstance(height, int) or not isinstance(width, int):
                fixed_width = fixed_height = True
                break
            fixed_height |= height > 0
            fixed_width |= width > 0

    width = max(region_size[0], page_size[0] if fixed_width else 0)
    height = max(region_size[1], page_size[1] if fixed_height else 0)
    return width + 2 * padding, height + 2 * padding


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
