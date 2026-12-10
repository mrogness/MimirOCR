"""Render corrected OCR text as source-line, reading, or original-page overlay PDFs.

Page geometry arrives in image pixels; layout code converts it to PDF points.
ExportPdfRequest controls font, page size, normalization, and fitting behavior.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from io import BytesIO
from itertools import groupby
from statistics import median
from typing import Callable, Iterable, List, Optional, Tuple
from xml.sax.saxutils import escape


from typing import TYPE_CHECKING

from backend.exporting.common import ExportArtifact, ExportError

if TYPE_CHECKING:
    from backend.api.schemas import ExportPdfRequest
from backend.exporting.reflow import build_source_regions, infer_reflow_paragraphs

logger = logging.getLogger(__name__)

# Fallback constants keep route imports safe in environments where reportlab
# is intentionally not installed (e.g., model-free/docs CI jobs).
LETTER = (612.0, 792.0)
A4 = (595.2755905511812, 841.8897637795277)

try:
    from reportlab.lib.pagesizes import A4, LETTER
    from reportlab.pdfgen import canvas
    from reportlab.platypus import Paragraph, SimpleDocTemplate
    from reportlab.lib.styles import ParagraphStyle
except ImportError as exc:  # pragma: no cover - runtime dependency guard
    canvas = None
    Paragraph = None
    SimpleDocTemplate = None
    ParagraphStyle = None
    _IMPORT_ERROR = exc
else:
    _IMPORT_ERROR = None

PAGE_SIZES = {
    "letter": LETTER,
    "a4": A4,
}


def _pdf_export_filename(project_name: str) -> str:
    """Use the project name with hyphenated whitespace and a PDF export suffix.

    Retain Unicode and ordinary punctuation, replacing filesystem/header-unsafe
    characters. Empty names fall back to project-export.pdf.
    """
    base = re.sub(r"\s+", "-", (project_name or "").strip())
    base = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', "-", base)
    return f"{base or 'project'}-export.pdf"


@dataclass
class LineLayout:
    """Normalized line text and its source bounding box in raster-image pixels."""
    text: str
    x_min: float
    y_min: float
    x_max: float
    y_max: float
    text_region: int | None = None


@dataclass
class RenderLine:
    """A wrapped output segment with indentation in PDF points and an optional blank-line
    marker.
    """
    text: str
    indent_pt: float
    is_blank: bool = False


def _line_text(
    raw_text: Optional[str],
    normalize_low_double_quote: bool,
    normalize_long_s: bool,
    normalize_double_oblique_hyphen: bool,
) -> str:
    """Trim a transcription, apply the requested historical-character replacements, and
    sanitize it for built-in PDF fonts.
    """
    text = (raw_text or "").strip()
    if normalize_low_double_quote:
        text = text.replace("\u201e", '"')

    if normalize_long_s:
        text = text.replace("ſ", "s")
        text = text.replace("ẛ", "s")

    if normalize_double_oblique_hyphen:
        # OCR can emit several historical oblique/two-em/three-em dash codepoints.
        text = re.sub(r"[⸗⸺⸻]", "-", text)

    return _sanitize_for_builtin_pdf_fonts(text)


def _sanitize_for_builtin_pdf_fonts(text: str) -> str:
    """Replace common Unicode punctuation/ligatures and encode unsupported Latin-1 glyphs as
    replacement characters.

    The built-in ReportLab font path does not preserve arbitrary Unicode; this helper
    prevents unsupported characters from rendering as missing-glyph boxes.
    """
    replacement_map = {
        "\u00A0": " ",
        "\u2018": "'",
        "\u2019": "'",
        "\u201A": "'",
        "\u201B": "'",
        "\u201C": '"',
        "\u201D": '"',
        "\u201F": '"',
        "\u2010": "-",
        "\u2011": "-",
        "\u2012": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2015": "-",
        "\u2212": "-",
        "\u2044": "/",
        "\uFB00": "ff",
        "\uFB01": "fi",
        "\uFB02": "fl",
        "\uFB03": "ffi",
        "\uFB04": "ffl",
    }

    normalized = "".join(replacement_map.get(ch, ch) for ch in text)
    # Built-in reportlab fonts are not full Unicode; this prevents black-box glyphs.
    return normalized.encode("latin-1", errors="replace").decode("latin-1")


def _extract_bbox(raw_bbox: Optional[str]) -> Optional[Tuple[float, float, float, float]]:
    """Decode a stored JSON dictionary into four float coordinates, returning None for
    malformed or nonnumeric geometry.
    """
    if not raw_bbox:
        return None

    try:
        bbox = json.loads(raw_bbox)
    except json.JSONDecodeError:
        return None

    if not isinstance(bbox, dict):
        return None

    x_min = bbox.get("x_min")
    y_min = bbox.get("y_min")
    x_max = bbox.get("x_max")
    y_max = bbox.get("y_max")

    if not all(isinstance(v, (int, float)) for v in (x_min, y_min, x_max, y_max)):
        return None

    return float(x_min), float(y_min), float(x_max), float(y_max)


def _word_wrap(text: str, max_width_pt: float, font_size: float) -> List[str]:
    """Wrap whitespace-separated text using an estimated glyph width rather than exact font
    metrics.

    Return one empty segment for empty text and preserve an oversized token rather than
    splitting the word itself.
    """
    if not text:
        return [""]

    # Average glyph width estimate across the built-in PDF fonts.
    avg_char_width = max(4.5, font_size * 0.22)
    max_chars = max(8, int(max_width_pt / avg_char_width))

    if len(text) <= max_chars:
        return [text]

    words = re.split(r"(\s+)", text)
    lines: List[str] = []
    current = ""
    for token in words:
        candidate = f"{current}{token}"
        if len(candidate) <= max_chars or not current:
            current = candidate
            continue

        lines.append(current.rstrip())
        current = token.lstrip()

    if current:
        lines.append(current.rstrip())

    return lines if lines else [text]


def _to_layout_lines(
    db_lines: Iterable,
    normalize_low_double_quote: bool,
    normalize_long_s: bool,
    normalize_double_oblique_hyphen: bool,
) -> List[LineLayout]:
    """Convert persisted lines with nonempty text and usable JSON boxes to normalized source-
    layout records.
    """
    prepared: List[LineLayout] = []

    for line in db_lines:
        text = _line_text(
            getattr(line, "corrected_text", None) or getattr(line, "ocr_text", None),
            normalize_low_double_quote,
            normalize_long_s,
            normalize_double_oblique_hyphen,
        )
        bbox = _extract_bbox(getattr(line, "bounding_box", None))
        if not text or not bbox:
            continue

        x_min, y_min, x_max, y_max = bbox
        prepared.append(LineLayout(text=text, x_min=x_min, y_min=y_min, x_max=x_max, y_max=y_max,
                                   text_region=getattr(line, "text_region", None)))

    return prepared


def _split_spread(lines: List[LineLayout], page_width: Optional[int]) -> Tuple[List[LineLayout], List[LineLayout], float]:
    """Partition lines by their left edge relative to the page midpoint and sort each side
    geometrically.

    Return left lines, right lines, and the midpoint; estimate the midpoint from line starts
    when the page width is unavailable.
    """
    if not lines:
        return [], [], 1.0

    if isinstance(page_width, int) and page_width > 0:
        midpoint = page_width / 2.0
    else:
        x_values = [line.x_min for line in lines]
        midpoint = (min(x_values) + max(x_values)) / 2.0

    left: List[LineLayout] = []
    right: List[LineLayout] = []

    for line in lines:
        if line.x_min < midpoint:
            left.append(line)
        else:
            right.append(line)

    left.sort(key=lambda l: (l.y_min, l.x_min))
    right.sort(key=lambda l: (l.y_min, l.x_min))
    return left, right, midpoint


def _render_lines_for_region(
    lines: List[LineLayout],
    *,
    region_start_x: float,
    region_width_px: float,
    content_width_pt: float,
    font_size: float,
) -> List[RenderLine]:
    """Convert source indentation to PDF points, wrap text, and insert blank lines for large
    vertical gaps.
    """
    if not lines:
        return []

    left_anchor = min(line.x_min for line in lines)
    line_heights = [max(1.0, line.y_max - line.y_min) for line in lines]
    typical_line_height = median(line_heights) if line_heights else 14.0
    pt_per_px = content_width_pt / max(1.0, region_width_px)

    rendered: List[RenderLine] = []
    prev_bottom: Optional[float] = None

    for line in lines:
        if prev_bottom is not None:
            gap = line.y_min - prev_bottom
            if gap > typical_line_height * 1.5:
                rendered.append(RenderLine(text="", indent_pt=0, is_blank=True))

        indent_px = max(0.0, line.x_min - max(left_anchor, region_start_x))
        indent_pt = indent_px * pt_per_px
        max_width_pt = max(50.0, content_width_pt - indent_pt)

        wrapped = _word_wrap(line.text, max_width_pt=max_width_pt, font_size=font_size)
        for segment in wrapped:
            rendered.append(RenderLine(text=segment, indent_pt=indent_pt, is_blank=False))

        prev_bottom = line.y_max

    return rendered


def _build_virtual_pages(db_page, request: ExportPdfRequest, content_width_pt: float) -> List[List[RenderLine]]:
    """Turn one source page into one output region or ordered left/right spread regions.

    Preserve an empty spread side so book-page sequencing is retained even when one side
    contains no usable text.
    """
    ordered = sorted(db_page.lines, key=lambda line: ((line.line_order or 10**9), line.id))
    lines = _to_layout_lines(
        ordered,
        normalize_low_double_quote=request.normalize_low_double_quote,
        normalize_long_s=request.normalize_long_s,
        normalize_double_oblique_hyphen=request.normalize_double_oblique_hyphen,
    )
    if not lines:
        return [[]]

    width_px = float(db_page.width or 1)

    if any(line.text_region is not None for line in lines):
        # Explicit regions take precedence over positional sorting. A side change
        # in a book spread starts a new virtual page, without changing region order.
        pages: List[List[RenderLine]] = []
        current: List[RenderLine] = []
        previous_side = None
        for _, group in groupby(lines, key=lambda line: line.text_region):
            region_lines = list(group)
            left = min(line.x_min for line in region_lines)
            right = max(line.x_max for line in region_lines)
            side = 0 if (left + right) / 2 < width_px / 2 else 1
            if request.spread_mode == "split-spread" and current and side != previous_side:
                pages.append(current)
                current = []
            if current:
                current.append(RenderLine(text="", indent_pt=0, is_blank=True))
            current.extend(_render_lines_for_region(
                region_lines, region_start_x=left, region_width_px=max(1, right - left),
                content_width_pt=content_width_pt, font_size=request.font_size,
            ))
            previous_side = side
        if current:
            pages.append(current)
        return pages or [[]]

    if request.spread_mode == "single":
        single = sorted(lines, key=lambda l: (l.y_min, l.x_min))
        return [
            _render_lines_for_region(
                single,
                region_start_x=0.0,
                region_width_px=width_px,
                content_width_pt=content_width_pt,
                font_size=request.font_size,
            )
        ]

    left_lines, right_lines, midpoint = _split_spread(lines, db_page.width)
    half_width = max(1.0, width_px / 2.0)

    left_render = _render_lines_for_region(
        left_lines,
        region_start_x=0.0,
        region_width_px=half_width,
        content_width_pt=content_width_pt,
        font_size=request.font_size,
    )
    right_render = _render_lines_for_region(
        right_lines,
        region_start_x=midpoint,
        region_width_px=half_width,
        content_width_pt=content_width_pt,
        font_size=request.font_size,
    )

    # Preserve book page sequencing even when a side has no text.
    return [left_render, right_render]


def _fit_lines_for_page(
    lines: List[RenderLine],
    *,
    content_width_pt: float,
    content_height_pt: float,
    base_font_size: float,
    line_spacing: float,
    fit_to_page: bool,
) -> Tuple[List[RenderLine], float, float]:
    """Wrap lines at the base font size and optionally shrink them to reduce vertical overflow.

    Return prepared segments, chosen font size, and leading. Shrinking is bounded by the
    scale and six-point minimum, so very dense content can still overflow.
    """
    if not lines:
        return [], base_font_size, base_font_size * line_spacing

    def _effective(font_size: float) -> Tuple[List[RenderLine], float]:
        """Rewrap nonblank segments for a candidate font size and estimate their total vertical
        height.
        """
        adjusted: List[RenderLine] = []
        for line in lines:
            if line.is_blank:
                adjusted.append(line)
                continue
            max_width = max(70.0, content_width_pt - line.indent_pt)
            wrapped = _word_wrap(line.text, max_width_pt=max_width, font_size=font_size)
            for segment in wrapped:
                adjusted.append(RenderLine(text=segment, indent_pt=line.indent_pt, is_blank=False))

        line_height = font_size * line_spacing
        return adjusted, len(adjusted) * line_height

    prepared, required_height = _effective(base_font_size)
    if required_height <= content_height_pt or not fit_to_page:
        return prepared, base_font_size, base_font_size * line_spacing

    scale = max(0.55, content_height_pt / max(1.0, required_height))
    shrunk_size = max(6.0, round(base_font_size * scale, 2))
    shrunk, _ = _effective(shrunk_size)
    return shrunk, shrunk_size, shrunk_size * line_spacing


def _render_reading_mode_pdf(
    *,
    db_pages: list,
    request: ExportPdfRequest,
    page_size: tuple[float, float],
    margin: float,
) -> BytesIO:
    """Infer paragraphs from source regions and flow them across PDF pages with capped
    indentation.

    Escape transcription text before passing it to ReportLab's paragraph markup parser.
    Raise ExportError for missing rendering dependencies or no usable paragraphs, and return
    a rewound BytesIO buffer.
    """
    if SimpleDocTemplate is None or Paragraph is None or ParagraphStyle is None:
        raise ExportError(
            status_code=500,
            detail=(
                "PDF export dependency missing. Install reportlab in the backend environment. "
                f"Import error: {_IMPORT_ERROR}"
            ),
        )

    regions = build_source_regions(
        db_pages,
        spread_mode=request.spread_mode,
        normalize_low_double_quote=request.normalize_low_double_quote,
        normalize_long_s=request.normalize_long_s,
    )
    paragraphs = infer_reflow_paragraphs(
        regions,
        join_historical_line_breaks=request.join_historical_line_breaks,
        normalize_double_oblique_hyphen=request.normalize_double_oblique_hyphen,
    )

    if not paragraphs:
        raise ExportError(status_code=400, detail="No usable OCR text available for PDF export")

    pdf_buffer = BytesIO()
    doc = SimpleDocTemplate(
        pdf_buffer,
        pagesize=page_size,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin,
        bottomMargin=margin,
    )
    leading = request.font_size * request.line_spacing
    base_style = ParagraphStyle(
        name="MimirBody",
        fontName=request.font_family,
        fontSize=request.font_size,
        leading=leading,
    )

    max_indent_ratio = 0.15
    max_indent_pt = 36.0
    content_width = max(1.0, page_size[0] - (margin * 2.0))

    story: list = []
    for index, paragraph in enumerate(paragraphs):
        first_indent_pt = min(
            max_indent_pt,
            max(0.0, min(max_indent_ratio, paragraph.first_line_indent_ratio) * content_width),
        )
        left_indent_pt = min(
            max_indent_pt,
            max(0.0, min(max_indent_ratio, paragraph.left_indent_ratio) * content_width),
        )
        style = ParagraphStyle(
            f"MimirBody{index}",
            parent=base_style,
            firstLineIndent=first_indent_pt,
            leftIndent=left_indent_pt,
            spaceBefore=max(0.0, paragraph.space_before_lines * leading),
        )

        escaped_text = escape(paragraph.text)
        # Sanitize after escaping so OCR markup-like characters are always text.
        sanitized_text = _sanitize_for_builtin_pdf_fonts(escaped_text)
        story.append(Paragraph(sanitized_text, style))

    doc.build(story)
    pdf_buffer.seek(0)
    return pdf_buffer


def ensure_pdf_dependency() -> None:
    """Raise an HTTP-adaptable ExportError when ReportLab's PDF canvas could not be imported."""
    if canvas is None:
        raise ExportError(
            status_code=500,
            detail=(
                "PDF export dependency missing. Install reportlab in the backend environment. "
                f"Import error: {_IMPORT_ERROR}"
            ),
        )


def build_pdf(project_name: str, db_pages: list, request: ExportPdfRequest, *, source_pdf_path: str | None = None,
              on_progress: Callable[[str, int, int], None] | None = None) -> ExportArtifact:
    """Render persisted review text with text-only layout or a positioned source overlay.

    Args:
        project_name: Display name used to derive the download filename.
        db_pages: Persisted pages with their line records and image dimensions.
        request: Font, paper, margins, text normalization, and fitting settings.
        source_pdf_path: Original document required for the positioned overlay export.
        on_progress: Optional overlay checkpoint callback receiving phase, completed pages, and total pages.

    Returns:
        ExportArtifact: An in-memory PDF stream with filename and media type.

    Raises:
        ExportError: The PDF dependency is unavailable or no usable text/pages
            can be exported.
    """
    ensure_pdf_dependency()
    if not db_pages:
        raise ExportError(status_code=400, detail="No OCR pages available for export")

    if request.layout_mode == "original-overlay":
        from backend.exporting.overlay_pdf import render_overlay_pdf

        try:
            buffer = render_overlay_pdf(db_pages, request, source_pdf_path, on_progress=on_progress)
        except ExportError:
            raise
        except Exception as exc:
            # Keep failures inside the HTTP exception boundary so CORS headers
            # reach the desktop UI instead of masking PDF errors as lost connectivity.
            logger.exception("Original-page PDF export failed for project %s", project_name)
            raise ExportError(status_code=500, detail=(
                f"Original PDF export failed ({type(exc).__name__}): {exc}"
            )) from exc
        return ExportArtifact(buffer, _pdf_export_filename(project_name), "application/pdf")

    page_size = PAGE_SIZES[request.page_size]
    page_width_pt, page_height_pt = page_size
    margin = request.margin_in * 72.0
    content_width = max(120.0, page_width_pt - (margin * 2.0))
    content_height = max(120.0, page_height_pt - (margin * 2.0))

    if request.layout_mode == "reading":
        pdf_buffer = _render_reading_mode_pdf(
            db_pages=db_pages,
            request=request,
            page_size=page_size,
            margin=margin,
        )
        filename = _pdf_export_filename(project_name)
        return ExportArtifact(pdf_buffer, filename, "application/pdf")

    pdf_buffer = BytesIO()
    pdf = canvas.Canvas(pdf_buffer, pagesize=page_size)

    for db_page in db_pages:
        virtual_pages = _build_virtual_pages(db_page, request, content_width)

        for virtual in virtual_pages:
            laid_out, font_size, leading = _fit_lines_for_page(
                virtual,
                content_width_pt=content_width,
                content_height_pt=content_height,
                base_font_size=request.font_size,
                line_spacing=request.line_spacing,
                fit_to_page=request.fit_text_to_page,
            )

            pdf.setFont(request.font_family, font_size)
            cursor_y = page_height_pt - margin

            for line in laid_out:
                cursor_y -= leading
                if cursor_y < margin:
                    break

                if line.is_blank:
                    continue

                pdf.drawString(margin + line.indent_pt, cursor_y, line.text)

            pdf.showPage()

    pdf.save()
    pdf_buffer.seek(0)

    filename = _pdf_export_filename(project_name)
    return ExportArtifact(pdf_buffer, filename, "application/pdf")
