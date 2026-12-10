"""Real PDF overlay geometry, source preservation, Unicode, and failure regressions."""
import hashlib
import json
from types import SimpleNamespace

import pymupdf as fitz
import pytest

from backend.api.schemas import ExportPdfRequest
from backend.exporting.common import ExportError
from backend.exporting.pdf import build_pdf


def line(identifier, order, text, box):
    return SimpleNamespace(id=identifier, line_order=order, corrected_text=text, ocr_text="wrong prediction",
                           bounding_box=json.dumps(dict(zip(("x_min", "y_min", "x_max", "y_max"), box))))


def source_document(tmp_path, rotation=0, cropped=False):
    path = tmp_path / "original.pdf"
    with fitz.open() as document:
        page = document.new_page(width=300, height=400)
        page.draw_rect(page.rect, color=None, fill=(.95, .9, .8))
        page.draw_rect(fitz.Rect(10, 350, 45, 380), color=None, fill=(1, 0, 0))
        page.insert_text((32, 97), "Old", fontsize=8)
        annotation = page.add_rect_annot(fitz.Rect(200, 330, 260, 360))
        annotation.set_colors(stroke=(0, 0, 1))
        annotation.update()
        if cropped:
            page.set_cropbox(fitz.Rect(10, 20, 290, 390))
        page.set_rotation(rotation)
        document.save(path)
    return path


def render(path, pages, **options):
    request = ExportPdfRequest(layout_mode="original-overlay", spread_mode="single", **options)
    return build_pdf("Newspaper", pages, request, source_pdf_path=str(path)).buffer.getvalue()


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
@pytest.mark.parametrize("cropped", [False, True])
def test_overlay_keeps_source_appearance_coordinates_and_unicode(tmp_path, rotation, cropped):
    path = source_document(tmp_path, rotation, cropped)
    original_hash = hashlib.sha256(path.read_bytes()).digest()
    with fitz.open(path) as source:
        rect = source[0].rect
        before = source[0].get_pixmap()
    width, height = rect.width, rect.height
    boxes = [fitz.Rect(.6*width, .3*height, .95*width, .4*height),
             fitz.Rect(.1*width, .2*height, .45*width, .275*height)]
    rows = [line(2, 1, "Right Æble ſ Ω", tuple(boxes[0] * 2)),
            line(1, 2, "Left ø Å", tuple(boxes[1] * 2))]
    page = SimpleNamespace(page_number=0, width=int(width*2), height=int(height*2), lines=rows[::-1])
    with fitz.open(stream=render(path, [page]), filetype="pdf") as result:
        assert len(result) == 1
        output = result[0]
        assert output.rect == rect
        text = output.get_text(sort=False)
        assert "Right Æble ſ Ω" in text and "Left ø Å" in text
        assert text.index("Right") < text.index("Left")
        assert "wrong prediction" not in text
        for phrase, box in zip(("Right Æble ſ Ω", "Left ø Å"), boxes):
            matches = output.search_for(phrase)
            assert matches
            assert all((match & box).get_area() == pytest.approx(match.get_area(), abs=.1) for match in matches)
        after = output.get_pixmap()
        # Content outside recognized lines (including excluded illustrations)
        # retains its original appearance even with crop boxes and rotation.
        for y in range(4, before.height - 4, 13):
            for x in range(4, before.width - 4, 11):
                if not any(fitz.Point(x, y) in box + (-2, -2, 2, 2) for box in boxes):
                    assert after.pixel(x, y) == before.pixel(x, y)
    assert hashlib.sha256(path.read_bytes()).digest() == original_hash


def test_split_spread_keeps_both_sides_and_region_positions(tmp_path):
    path = source_document(tmp_path)
    page = SimpleNamespace(page_number=0, width=300, height=400, lines=[
        line(2, 1, "RightFirst", (190, 80, 280, 110)),
        line(1, 2, "LeftSecond", (20, 80, 110, 110)),
    ])
    request = ExportPdfRequest(layout_mode="original-overlay", spread_mode="split-spread")
    data = build_pdf("Spread", [page], request, source_pdf_path=str(path)).buffer.getvalue()
    with fitz.open(stream=data, filetype="pdf") as document:
        assert len(document) == 2
        assert all(page.rect == fitz.Rect(0, 0, 150, 400) for page in document)
        assert "LeftSecond" in document[0].get_text()
        assert "RightFirst" not in document[0].get_text()
        assert "RightFirst" in document[1].get_text()
        assert "LeftSecond" not in document[1].get_text()
        assert document[1].search_for("RightFirst")[0].x0 >= 40


def test_long_correction_is_fitted_without_clipping_and_existing_text_is_replaced(tmp_path):
    path = source_document(tmp_path)
    text = "A corrected transcription that is considerably longer than its source"
    page = SimpleNamespace(page_number=0, width=300, height=400,
                           lines=[line(1, 1, text, (30, 80, 140, 110))])
    with fitz.open(stream=render(path, [page]), filetype="pdf") as document:
        assert text in document[0].get_text().replace("\n", " ")
        assert "Old" not in document[0].get_text()
        for word in document[0].get_text("words"):
            assert 30 <= word[0] <= word[2] <= 140
            assert 80 <= word[1] <= word[3] <= 110


@pytest.mark.parametrize("box", [None, "not JSON", json.dumps({"x_min": float("nan")}),
                                     json.dumps(dict(x_min=5, y_min=5, x_max=5, y_max=9))])
def test_unpositioned_text_fails_instead_of_silently_disappearing(tmp_path, box):
    path = source_document(tmp_path)
    row = line(1, 1, "Text", (0, 0, 10, 10))
    row.bounding_box = box
    page = SimpleNamespace(page_number=0, width=300, height=400, lines=[row])
    with pytest.raises(ExportError, match="no usable position"):
        render(path, [page])


def test_missing_source_mismatched_pages_and_gutter_crossing_report_actions(tmp_path):
    page = SimpleNamespace(page_number=0, width=300, height=400,
                           lines=[line(1, 1, "Heading", (20, 30, 280, 60))])
    with pytest.raises(ExportError, match="Original PDF unavailable"):
        render(tmp_path / "missing.pdf", [page])
    path = source_document(tmp_path)
    with pytest.raises(ExportError, match="do not match"):
        render(path, [page, page])
    request = ExportPdfRequest(layout_mode="original-overlay", spread_mode="split-spread")
    with pytest.raises(ExportError, match="One page per scan"):
        build_pdf("Heading", [page], request, source_pdf_path=str(path))


def test_empty_pages_and_empty_spread_sides_are_retained(tmp_path):
    path = tmp_path / "partly-empty.pdf"
    with fitz.open() as document:
        document.new_page(width=300, height=400)
        document.new_page(width=300, height=400)
        document.save(path)
    pages = [SimpleNamespace(page_number=0, width=300, height=400,
                             lines=[line(1, 1, "Only left", (20, 20, 120, 45))]),
             SimpleNamespace(page_number=1, width=300, height=400, lines=[])]
    request = ExportPdfRequest(layout_mode="original-overlay", spread_mode="split-spread")
    artifact = build_pdf("Empty sides", pages, request, source_pdf_path=str(path))
    with fitz.open(stream=artifact.buffer.getvalue(), filetype="pdf") as document:
        assert len(document) == 4
        assert "Only left" in document[0].get_text()
        assert all(not page.get_text().strip() for page in list(document)[1:])


@pytest.mark.parametrize("spread", ["single", "split-spread"])
@pytest.mark.parametrize("rotation", [0, 90])
def test_multiple_nonblank_pages_do_not_invalidate_source_graft_maps(tmp_path, spread, rotation):
    path = tmp_path / "multiple-nonblank-pages.pdf"
    with fitz.open() as document:
        for number in range(3):
            page = document.new_page(width=300, height=400)
            page.draw_rect(fitz.Rect(10, 200, 100, 300), fill=(.3, number*.2, .4))
            page.insert_text((20, 50), f"Original page {number + 1}")
            page.set_rotation(rotation)
        document.save(path)
    source_bytes = path.read_bytes()
    width, height = (400, 300) if rotation else (300, 400)
    pages = [SimpleNamespace(page_number=number, width=width, height=height,
                             lines=[line(number + 1, 1, f"Corrected page {number + 1}", (20, 30, 140, 60))])
             for number in range(3)]
    request = ExportPdfRequest(layout_mode="original-overlay", spread_mode=spread)
    artifact = build_pdf("Multiple pages", pages, request, source_pdf_path=str(path))
    with fitz.open(stream=artifact.buffer.getvalue(), filetype="pdf") as document:
        stride = 2 if spread == "split-spread" else 1
        assert len(document) == 3 * stride
        for number in range(3):
            assert f"Corrected page {number + 1}" in document[number * stride].get_text()
    assert path.read_bytes() == source_bytes
