"""Place corrected OCR lines on source PDF pages without reflowing their regions."""
from io import BytesIO
import json
from math import isfinite
from pathlib import Path
import re

from backend.exporting.common import ExportError


def _transcription(line, request):
    """Apply requested modernization while retaining Unicode and corrected text."""
    text = getattr(line, "corrected_text", None)
    if text is None or text == "":
        text = getattr(line, "ocr_text", None) or ""
    if request.normalize_long_s:
        text = text.replace("ſ", "s").replace("ẛ", "s")
    if request.normalize_low_double_quote:
        text = text.replace("„", '"')
    if request.normalize_double_oblique_hyphen:
        text = re.sub(r"[⸗⸺⸻]", "-", text)
    return " ".join(text.split())


def _line_rectangle(line, page, source_rect, fitz):
    """Map persisted raster coordinates to the source PDF's visible, rotated page."""
    try:
        box = json.loads(line.bounding_box or "null")
        values = [float(box[key]) for key in ("x_min", "y_min", "x_max", "y_max")]
        width, height = float(page.width), float(page.height)
        if not all(isfinite(value) for value in (*values, width, height)) or min(width, height) <= 0:
            raise ValueError("Non-finite geometry")
        if values[2] <= values[0] or values[3] <= values[1]:
            raise ValueError("Empty geometry")
        if values[0] < 0 or values[1] < 0 or values[2] > width or values[3] > height:
            raise ValueError("Geometry outside raster")
        return fitz.Rect(values[0] * source_rect.width / width, values[1] * source_rect.height / height,
                         values[2] * source_rect.width / width, values[3] * source_rect.height / height)
    except (AttributeError, TypeError, ValueError, KeyError) as exc:
        raise ExportError(status_code=422, detail=(
            f"Page {page.page_number + 1}, line {line.id} has no usable position. "
            "Rerun OCR or choose a text-only export."
        )) from exc


def _page_slices(rect, split, fitz):
    """Return the full visible page or its left/right halves, retaining empty sides."""
    if not split:
        return [rect]
    middle = rect.width / 2
    return [fitz.Rect(0, 0, middle, rect.height), fitz.Rect(middle, 0, rect.width, rect.height)]


def _fit_line(text, box, page_rect, font, maximum_size, fitz):
    """Measure actual fallback-font glyphs and fit an entire corrected line into its box."""
    if any(not font.has_glyph(ord(character)) for character in text):
        # Use one embedded Unicode font for the line so fitting and PDF text
        # selection use the same font metrics as the rendered glyphs.
        font = fitz.Font("cjk")
    for character in text:
        if not font.has_glyph(ord(character)):
            raise ExportError(status_code=422, detail=f"The export font cannot render U+{ord(character):04X}.")
    inset = min(.2, box.width * .01, box.height * .01)
    size = min(maximum_size, (box.width - 2*inset) / font.text_length(text, fontsize=1),
               (box.height - 2*inset) / (font.ascender - font.descender))
    writer = fitz.TextWriter(page_rect)
    writer.append((box.x0 + inset, box.y0 + inset + size * font.ascender), text, font=font, fontsize=size)
    return writer


def _copy_visible_page(source, number, normalized, fitz):
    """Copy the displayed crop and rotation into a zero-origin PDF page without rasterizing."""
    original = source[number]
    visible, rotation = original.rect, original.rotation
    original.set_rotation(0)
    target = normalized.new_page(width=visible.width, height=visible.height)
    if original.get_contents():
        target.show_pdf_page(target.rect, source, number, rotate=-rotation)


def _render_page(output, source, number, db_page, request, font, fitz, on_page_done=None):
    """Copy one source page, then place ordered lines on its full page or spread halves."""
    source_page = source[number]
    rect = source_page.rect
    rows = []
    for line in sorted(db_page.lines, key=lambda row: (row.line_order or 10**9, row.id)):
        text = _transcription(line, request)
        if text:
            rows.append((line, text, _line_rectangle(line, db_page, rect, fitz)))
    slices = _page_slices(rect, request.spread_mode == "split-spread", fitz)
    if len(slices) == 2:
        middle = rect.width / 2
        for line, _, box in rows:
            if box.x0 < middle < box.x1:
                raise ExportError(status_code=422, detail=(
                    f"Page {number + 1}, line {line.id} crosses the spread split. "
                    "Choose One page per scan to preserve this layout."
                ))
    for clip in slices:
        page = output.new_page(width=clip.width, height=clip.height)
        if source_page.get_contents():
            page.show_pdf_page(page.rect, source, number, clip=clip)
        local_rows = [(text, box - (clip.x0, clip.y0, clip.x0, clip.y0))
                      for _, text, box in rows if (box & clip).get_area() > 0]
        # Remove pre-existing PDF text under the replacement lines to avoid
        # duplicate selection. Images and vector illustrations remain intact.
        for _, box in local_rows:
            page.add_redact_annot(box, fill=False, cross_out=False)
        if local_rows:
            page.apply_redactions(images=0, graphics=0, text=0)
        for _, box in local_rows:
            page.draw_rect(box, color=None, fill=(1, 1, 1), overlay=True)
        for text, box in local_rows:
            writer = _fit_line(text, box, page.rect, font, request.font_size, fitz)
            writer.write_text(page, color=(0, 0, 0))
        if on_page_done:
            on_page_done()
    return len(rows)


def render_overlay_pdf(db_pages, request, source_pdf_path, *, on_progress=None):
    """Build a visible, selectable transcription over an independent source PDF copy.

    Original page sizes and source graphics are retained. Paper size, margins,
    paragraph wrapping, and line spacing do not apply. Font size is an upper
    bound; fitting uses each stored line box and never drops overflow text.
    """
    import pymupdf as fitz

    total_pages = len(db_pages) * (2 if request.spread_mode == "split-spread" else 1)
    if on_progress:
        on_progress("preparing", 0, total_pages)
    if not source_pdf_path or not Path(source_pdf_path).is_file():
        raise ExportError(status_code=400, detail="Original PDF unavailable. Choose a text-only export or rerun OCR.")
    if not isfinite(request.font_size) or request.font_size <= 0:
        raise ExportError(status_code=422, detail="Text size must be finite and positive.")
    try:
        source = fitz.open(source_pdf_path)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ExportError(status_code=400, detail="Unable to open the original PDF for export.") from exc
    with source, fitz.open() as normalized, fitz.open() as output:
        if not source.is_pdf:
            raise ExportError(status_code=400, detail="The saved source is not a PDF. Rerun OCR before exporting.")
        if source.needs_pass:
            raise ExportError(status_code=400, detail="The original PDF is password protected.")
        numbers = [page.page_number for page in db_pages]
        if sorted(numbers) != list(range(source.page_count)):
            raise ExportError(status_code=409, detail="OCR pages do not match the original PDF. Rerun OCR before exporting.")
        # Form-page copying omits annotations; bake their visible appearance
        # into this in-memory copy before copying page content.
        source.bake()
        font = fitz.Font({"Times-Roman": "tiro", "Helvetica": "helv", "Courier": "cour"}[request.font_family])
        ordered_pages = sorted(db_pages, key=lambda item: item.page_number)
        # show_pdf_page caches a graft map sized for its source PDF's object
        # table. Finish building that source before any output page copies it;
        # adding further source pages can otherwise cause FzErrorArgument:
        # "source object number out of range" on a later nonblank page.
        for page in ordered_pages:
            _copy_visible_page(source, page.page_number, normalized, fitz)
        constructed = 0

        def on_page_done():
            """Count only fully drawn output pages, including empty spread halves."""
            nonlocal constructed
            constructed += 1
            if on_progress:
                on_progress("rendering", constructed, total_pages)

        if on_progress:
            on_progress("rendering", 0, total_pages)
        count = 0
        for page in ordered_pages:
            count += _render_page(output, normalized, page.page_number, page, request, font, fitz, on_page_done)
        if not count:
            raise ExportError(status_code=400, detail="No usable OCR text available for PDF export")
        if on_progress:
            on_progress("finalizing", constructed, total_pages)
        output.subset_fonts()
        return BytesIO(output.tobytes(garbage=4, deflate=True))
