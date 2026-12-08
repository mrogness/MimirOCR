"""Live PDF progress, constructed-page counting, failures, and bounded retention."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import pytest

from backend.api.routes import export
from backend.exporting import overlay_pdf
from backend.exporting.common import ExportError
from backend.services.export_progress import ExportProgressStore
from backend.tests.test_export_routes import export_client, positioned_export_client


@pytest.fixture(autouse=True)
def isolated_progress(monkeypatch):
    store = ExportProgressStore()
    monkeypatch.setattr(export, "export_progress", store)
    return store


def test_real_pdf_reports_completed_spread_half_while_download_is_pending(positioned_export_client, monkeypatch):
    ready, release = Event(), Event()
    checkpoints = []
    original = overlay_pdf.render_overlay_pdf

    def paused_render(pages, request, path, *, on_progress=None):
        def checkpoint(phase, completed, total):
            checkpoints.append((phase, completed, total))
            on_progress(phase, completed, total)
            if phase == "rendering" and completed == 1:
                ready.set()
                assert release.wait(10), "Test did not release the paused export"
        return original(pages, request, path, on_progress=checkpoint)

    monkeypatch.setattr(overlay_pdf, "render_overlay_pdf", paused_render)
    ticket = str(uuid4())
    status_url = f"/export/projects/1/pdf/progress/{ticket}"
    assert positioned_export_client.get(status_url).status_code == 404
    with ThreadPoolExecutor(max_workers=1) as executor:
        pending = executor.submit(positioned_export_client.get, "/export/projects/1/pdf", params={
            "layout_mode": "original-overlay", "spread_mode": "split-spread", "progress_id": ticket,
        })
        try:
            assert ready.wait(10), "Export did not reach the first completed output page"
            snapshot = positioned_export_client.get(status_url)
            assert snapshot.status_code == 200
            assert snapshot.json() == dict(status="running", phase="rendering", completed_pages=1, total_pages=2, error="")
            assert not pending.done()
            assert positioned_export_client.get(f"/export/projects/2/pdf/progress/{ticket}").status_code == 404
        finally:
            release.set()
        response = pending.result(timeout=10)
    assert response.status_code == 200 and response.content.startswith(b"%PDF-")
    assert checkpoints == [("preparing", 0, 2), ("rendering", 0, 2), ("rendering", 1, 2),
                           ("rendering", 2, 2), ("finalizing", 2, 2)]
    snapshot = positioned_export_client.get(status_url).json()
    assert snapshot == dict(status="succeeded", phase="completed", completed_pages=2, total_pages=2, error="")
    repeated = positioned_export_client.get("/export/projects/1/pdf", params={
        "layout_mode": "original-overlay", "progress_id": ticket,
    })
    assert repeated.status_code == 409
    assert positioned_export_client.get(status_url).json() == snapshot


def test_failed_export_retains_error_and_does_not_fake_completed_pages(export_client):
    ticket = str(uuid4())
    response = export_client.get("/export/projects/1/pdf", params={
        "layout_mode": "original-overlay", "spread_mode": "single", "progress_id": ticket,
    })
    assert response.status_code == 422
    status = export_client.get(f"/export/projects/1/pdf/progress/{ticket}").json()
    assert status["status"] == "failed"
    assert status["completed_pages"] == 0 and status["total_pages"] == 1
    assert "line 103" in status["error"]


def test_progress_id_validation_and_unsupported_layout(export_client):
    assert export_client.get("/export/projects/1/pdf/progress/not-a-uuid").status_code == 422
    response = export_client.get("/export/projects/1/pdf", params={"progress_id": str(uuid4())})
    assert response.status_code == 422


def test_store_bounds_live_requests_and_evicts_finished_requests():
    store = ExportProgressStore(limit=2)
    store.start("first", 1, 2)
    store.start("second", 2, 3)
    with pytest.raises(ExportError, match="already started"):
        store.start("first", 9, 1)
    with pytest.raises(ExportError, match="Too many"):
        store.start("third", 1, 1)
    store.finish("first")
    store.start("third", 1, 1)
    assert store.get("first", 1) is None
    assert store.get("second", 2)["status"] == "running"


def test_store_expires_only_terminal_records_and_returns_detached_monotone_counts(monkeypatch):
    from backend.services import export_progress as module
    clock = [0]
    monkeypatch.setattr(module, "monotonic", lambda: clock[0])
    store = ExportProgressStore(retention_seconds=5)
    store.start("active", 1, 3)
    store.start("failed", 1, 3)
    store.finish("failed", "Invalid source")
    store.update("active", "rendering", 2, 3)
    store.update("active", "rendering", 1, 3)
    snapshot = store.get("active", 1)
    assert snapshot["completed_pages"] == 2
    snapshot["completed_pages"] = 99
    assert store.get("active", 1)["completed_pages"] == 2
    clock[0] = 6
    assert store.get("failed", 1) is None
    assert store.get("active", 1)["status"] == "running"
