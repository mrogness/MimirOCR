"""Exercise real export builders through HTTP, with isolated SQLite records."""
from io import BytesIO
import asyncio
import json
import zipfile
import fitz

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.api.deps import get_db
from backend.api.routes.export import _response, router
from backend.exporting import pdf
from backend.exporting.common import ExportArtifact
from backend.persistence.models import Base, Line, Page, Project


@pytest.fixture
def export_client(tmp_path):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    image = tmp_path / "line.png"
    image.write_bytes(b"line image bytes")
    source = tmp_path / "source.pdf"
    with fitz.open() as document:
        document.new_page(width=500, height=600)
        document.save(source)
    bbox = json.dumps({"x_min": 10, "y_min": 10, "x_max": 400, "y_max": 30})
    with sessions() as db:
        db.add_all([Project(id=1, name="My Book!", source_pdf_path=str(source)), Project(id=2, name="Empty")])
        db.add_all([Page(id=10, project_id=1, page_number=0, width=1000, height=1200),
                    Page(id=20, project_id=2, page_number=0, width=1000, height=1200)])
        db.add_all([
            Line(id=101, page_id=10, line_order=2, img_path=str(image), bounding_box=bbox,
                 ocr_text="wrong", corrected_text="Æble, ø og Å"),
            Line(id=102, page_id=10, line_order=1, img_path=str(image), bounding_box=bbox,
                 ocr_text="First", corrected_text=""),
            Line(id=103, page_id=10, line_order=3, img_path=str(tmp_path / "missing.png"),
                 ocr_text="Missing image"),
        ])
        db.commit()

    def override_db():
        with sessions() as db:
            yield db

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            yield client
    finally:
        engine.dispose()


@pytest.mark.parametrize("layout", ["source-lines", "reading"])
def test_pdf_get_and_post_preserve_export_headers_and_generate_pdf(export_client, layout):
    url = "/export/projects/1/pdf"
    get = export_client.get(url, params={"layout_mode": layout, "spread_mode": "single"})
    post = export_client.post(url, json={"layout_mode": layout, "spread_mode": "single"})
    for response in (get, post):
        assert response.status_code == 200
        assert response.headers["content-type"] == "application/pdf"
        assert response.headers["content-disposition"] == 'attachment; filename="My-Book!-export.pdf"'
        assert response.content.startswith(b"%PDF-")
        assert response.content.rstrip().endswith(b"%%EOF")
        assert int(response.headers["content-length"]) == len(response.content)


@pytest.mark.parametrize("media_type,filename", [("application/pdf", "book-export.pdf"), ("application/zip", "training.zip")])
def test_binary_download_uses_bounded_blocks_and_preserves_every_byte(media_type, filename):
    payload = bytes(range(256)) * 4096 + b"\x00\nlast block\xff"
    buffer = BytesIO(payload)
    response = _response(ExportArtifact(buffer, filename, media_type))

    async def collect():
        return [chunk async for chunk in response.body_iterator]

    chunks = asyncio.run(collect())
    assert len(chunks) == 5
    assert [len(chunk) for chunk in chunks[:4]] == [256 * 1024] * 4
    assert b"".join(chunks) == payload
    assert response.headers["content-length"] == str(len(payload))
    assert response.headers["content-type"] == media_type
    assert filename in response.headers["content-disposition"]
    assert buffer.closed


def test_training_export_preserves_filenames_corrected_text_and_pair_order(export_client):
    response = export_client.get("/export/projects/1/training-data")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    assert response.headers["content-disposition"] == 'attachment; filename="project_1_my-book_training_data.zip"'
    with zipfile.ZipFile(BytesIO(response.content)) as archive:
        first = "project_1_my-book/proj0001_p0001_l0001_102"
        second = "project_1_my-book/proj0001_p0001_l0002_101"
        assert archive.namelist() == [first + ".png", first + ".gt.txt", second + ".png", second + ".gt.txt"]
        assert archive.read(first + ".gt.txt").decode("utf-8") == "First"
        assert archive.read(second + ".gt.txt").decode("utf-8") == "Æble, ø og Å"
        assert archive.read(second + ".png") == b"line image bytes"


@pytest.mark.parametrize("format", ["pdf", "training-data"])
def test_missing_project_still_returns_404(export_client, format):
    response = export_client.get(f"/export/projects/999/{format}")
    assert response.status_code == 404
    assert response.json()["detail"] == "Project not found"


@pytest.mark.parametrize("format,params,detail", [
    ("pdf", {"layout_mode": "reading"}, "No usable OCR text available for PDF export"),
    ("training-data", {}, "No line image/text pairs available for training data export"),
])
def test_empty_exports_preserve_errors(export_client, format, params, detail):
    response = export_client.get(f"/export/projects/2/{format}", params=params)
    assert response.status_code == 400
    assert response.json()["detail"] == detail


def test_pdf_dependency_error_precedes_project_lookup(export_client, monkeypatch):
    monkeypatch.setattr(pdf, "canvas", None)
    monkeypatch.setattr(pdf, "_IMPORT_ERROR", ImportError("test missing reportlab"))
    response = export_client.get("/export/projects/999/pdf")
    assert response.status_code == 500
    assert "PDF export dependency missing" in response.json()["detail"]


@pytest.mark.parametrize("layout", ["source-lines", "reading"])
def test_pdf_contains_corrected_text_instead_of_original_prediction(export_client, layout):
    response = export_client.get("/export/projects/1/pdf", params={"layout_mode": layout, "spread_mode": "single", "page_size": "a4"})
    assert response.status_code == 200
    with fitz.open(stream=response.content, filetype="pdf") as document:
        assert document.page_count == 1
        text = "".join(page.get_text() for page in document)
        assert "Æble, ø og Å" in text
        assert "wrong" not in text
        assert "First" in text
        assert document[0].rect.width == pytest.approx(595.28, abs=0.1)


def test_source_layout_preserves_both_sides_of_a_spread(export_client):
    response = export_client.get("/export/projects/1/pdf", params={"spread_mode": "split-spread"})
    assert response.status_code == 200
    with fitz.open(stream=response.content, filetype="pdf") as document:
        assert document.page_count == 2
        assert "Æble" in document[0].get_text()
        assert document[1].get_text().strip() == ""


@pytest.fixture
def positioned_export_client(export_client):
    generator = export_client.app.dependency_overrides[get_db]()
    db = next(generator)
    try:
        db.delete(db.get(Line, 103))
        db.get(Line, 101).bounding_box = json.dumps({"x_min": 10, "y_min": 60, "x_max": 400, "y_max": 90})
        db.commit()
        yield export_client
    finally:
        generator.close()


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_original_overlay_is_available_through_both_export_routes(positioned_export_client, method):
    options = {"layout_mode": "original-overlay", "spread_mode": "single"}
    response = (positioned_export_client.get("/export/projects/1/pdf", params=options) if method == "GET"
                else positioned_export_client.post("/export/projects/1/pdf", json=options))
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == 'attachment; filename="My-Book!-export.pdf"'
    with fitz.open(stream=response.content, filetype="pdf") as document:
        assert document[0].rect == fitz.Rect(0, 0, 500, 600)
        assert "Æble, ø og Å" in document[0].get_text()
        assert "wrong" not in document[0].get_text()


def test_overlay_route_reports_unpositioned_text(export_client):
    response = export_client.post("/export/projects/1/pdf", json={"layout_mode": "original-overlay", "spread_mode": "single"})
    assert response.status_code == 422
    assert "line 103" in response.json()["detail"]


def test_unexpected_overlay_error_reaches_browser_as_json_with_cors(monkeypatch, caplog):
    from types import SimpleNamespace
    from backend.main import app
    from backend.api.routes import export
    from backend.exporting import overlay_pdf

    def fail(*args, **kwargs):
        raise RuntimeError("source object number out of range")

    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: object())
    monkeypatch.setattr(export.repository, "get_project", lambda *args, **kwargs:
                        SimpleNamespace(name="Test", source_pdf_path="test.pdf"))
    monkeypatch.setattr(export.repository, "list_project_pages", lambda *args, **kwargs: [object()])
    monkeypatch.setattr(overlay_pdf, "render_overlay_pdf", fail)
    client = TestClient(app, raise_server_exceptions=False)
    response = client.get("/export/projects/16/pdf", params={"layout_mode": "original-overlay"},
                          headers={"Origin": "http://localhost:1420"})
    assert response.status_code == 500
    assert response.headers["access-control-allow-origin"] == "http://localhost:1420"
    assert "source object number out of range" in response.json()["detail"]
    assert "Original-page PDF export failed" in caplog.text


@pytest.mark.parametrize("layout", ["source-lines", "reading", "original-overlay"])
@pytest.mark.parametrize("name,expected", [
    ("Hvilken Retning", "Hvilken-Retning-export.pdf"),
    ("Æble ø Å – 日記", "Æble-ø-Å-–-日記-export.pdf"),
])
def test_browser_can_read_project_named_pdf_downloads(positioned_export_client, monkeypatch, layout, name, expected):
    from urllib.parse import unquote
    from backend.main import app

    override = positioned_export_client.app.dependency_overrides[get_db]
    generator = override()
    db = next(generator)
    try:
        db.get(Project, 1).name = name
        db.commit()
    finally:
        generator.close()
    monkeypatch.setitem(app.dependency_overrides, get_db, override)
    client = TestClient(app, raise_server_exceptions=False)
    try:
        response = client.get("/export/projects/1/pdf", params={"layout_mode": layout, "spread_mode": "single"},
                              headers={"Origin": "http://localhost:1420"})
    finally:
        client.close()
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:1420"
    assert "content-disposition" in response.headers["access-control-expose-headers"].lower()
    disposition = response.headers["content-disposition"]
    if "filename*=" in disposition:
        actual = unquote(disposition.split("filename*=UTF-8''", 1)[1])
    else:
        actual = disposition.split('filename="', 1)[1].rstrip('"')
    assert actual == expected
