from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.api.deps import get_db
from backend.api.routes import ocr as ocr_routes
from backend.services import ocr_jobs
from backend.persistence.models import Base, Project, Page, Line
from backend.api.routes import projects as project_routes
from backend.services.job_store import JobStore
from backend.runtime.gate import RuntimeGate


@pytest.fixture(autouse=True)
def reset_ocr_runtime(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ocr_jobs, "runtime_gate", RuntimeGate())
    store = JobStore()
    monkeypatch.setattr(ocr_routes, "job_store", store)
    monkeypatch.setattr(ocr_jobs, "job_store", store)
    monkeypatch.setattr(ocr_jobs, "get_temp_dir", lambda: tmp_path / "tmp")
    monkeypatch.setattr(ocr_jobs, "get_output_dir", lambda: tmp_path / "output")


@pytest.fixture(name="ocr_api_client")
def fixture_ocr_api_client():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    with sessions() as db:
        db.add(Project(id=1, name="OCR Test Project"))
        db.add(Project(id=2, name="Other Project"))
        db.commit()

    def override_db():
        with sessions() as db:
            yield db

    app = FastAPI()
    app.include_router(ocr_routes.router)
    app.include_router(project_routes.router)
    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            client.sessions = sessions
            yield client
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _register_upload(project_id: int = 1):
    return ocr_routes.job_store.register_upload(
        project_id=project_id,
        filename="book.pdf",
        stored_path="/tmp/book.pdf",
    )


def test_start_job_and_list_and_get_job(ocr_api_client, monkeypatch: pytest.MonkeyPatch):
    class NoopThread:
        def __init__(self, *args, **kwargs):
            pass

        def start(self):
            return None

    monkeypatch.setattr(ocr_jobs, "Thread", NoopThread)

    upload = _register_upload(project_id=1)
    start = ocr_api_client.post(
        "/ocr/projects/1/jobs",
        json={"upload_id": upload.upload_id, "config": {"dpi": 300}},
    )
    assert start.status_code == 200
    payload = start.json()
    assert payload["project_id"] == 1
    assert payload["upload_id"] == upload.upload_id
    assert payload["status"] == "queued"

    job_id = payload["job_id"]
    get_one = ocr_api_client.get(f"/ocr/jobs/{job_id}")
    assert get_one.status_code == 200
    assert get_one.json()["job_id"] == job_id

    listed = ocr_api_client.get("/ocr/projects/1/jobs")
    assert listed.status_code == 200
    jobs = listed.json()["jobs"]
    assert len(jobs) == 1
    assert jobs[0]["job_id"] == job_id


def test_start_job_rejects_concurrent_runs(ocr_api_client, monkeypatch: pytest.MonkeyPatch):
    class HoldThread:
        def __init__(self, *args, **kwargs):
            pass

        def start(self):
            return None

    monkeypatch.setattr(ocr_jobs, "Thread", HoldThread)

    first_upload = _register_upload(project_id=1)
    first = ocr_api_client.post(
        "/ocr/projects/1/jobs",
        json={"upload_id": first_upload.upload_id, "config": {}},
    )
    assert first.status_code == 200

    second_upload = _register_upload(project_id=1)
    second = ocr_api_client.post(
        "/ocr/projects/1/jobs",
        json={"upload_id": second_upload.upload_id, "config": {}},
    )
    assert second.status_code == 409
    assert second.json()["detail"]["code"] == "ocr_job_already_running"


def test_start_job_upload_validation_errors(ocr_api_client):
    missing = ocr_api_client.post(
        "/ocr/projects/1/jobs",
        json={"upload_id": "missing", "config": {}},
    )
    assert missing.status_code == 404

    wrong_upload = _register_upload(project_id=2)
    mismatch = ocr_api_client.post(
        "/ocr/projects/1/jobs",
        json={"upload_id": wrong_upload.upload_id, "config": {}},
    )
    assert mismatch.status_code == 400
    assert ocr_routes.job_store.get_upload(wrong_upload.upload_id) is not None


def test_saved_source_survives_empty_token_store_and_supports_repeated_runs(ocr_api_client, tmp_path, monkeypatch):
    source = tmp_path / "saved.pdf"
    source.write_bytes(b"stored source")
    with ocr_api_client.sessions() as db:
        project = db.get(Project, 1)
        project.source_pdf_path, project.source_pdf_name = str(source), "saved.pdf"
        db.add(Page(id=10, project_id=1, page_number=0))
        db.add(Line(id=100, page_id=10, corrected_text="Retain my correction"))
        db.commit()
    calls = []

    class HoldThread:
        def __init__(self, **kwargs):
            calls.append(kwargs["kwargs"])

        def start(self):
            pass

    monkeypatch.setattr(ocr_jobs, "Thread", HoldThread)
    config = {"dpi": 400, "binarization_threshold": 145, "page_masks": {"pages": {"1": {
        "include": [{"x0": .1, "y0": .1, "x1": .8, "y1": .8}],
    }}}}
    job_ids = []
    for _ in range(2):
        response = ocr_api_client.post("/ocr/projects/1/jobs", json={"config": config})
        assert response.status_code == 200, response.text
        assert response.json()["upload_id"] is None
        job_ids.append(response.json()["job_id"])
        busy = ocr_api_client.post("/ocr/projects/1/jobs", json={})
        assert busy.status_code == 409
        ocr_jobs.runtime_gate.finish_job(job_ids[-1])
    assert len(set(job_ids)) == 2
    assert all(call["source_pdf_path"] == str(source) for call in calls)
    assert calls[0]["request_config"].page_masks.for_page(0).include[0].x0 == .1
    assert calls[0]["request_config"].binarization_threshold == 145
    assert ocr_api_client.get("/projects/1").json()["has_ocr_output"] is True
    with ocr_api_client.sessions() as db:
        assert db.get(Line, 100).corrected_text == "Retain my correction"
    assert source.read_bytes() == b"stored source"


@pytest.mark.parametrize("kind,status", [("unset", 400), ("missing", 404), ("directory", 404)])
def test_saved_source_validation_releases_gate_without_changing_run_count(ocr_api_client, tmp_path, kind, status):
    with ocr_api_client.sessions() as db:
        db.get(Project, 1).source_pdf_path = None if kind == "unset" else str(tmp_path if kind == "directory" else tmp_path / "missing.pdf")
        db.commit()
    response = ocr_api_client.post("/ocr/projects/1/jobs", json={})
    assert response.status_code == status
    assert "PDF" in response.json()["detail"]
    assert ocr_jobs.runtime_gate.snapshot()["runtime_state"] == "idle"
    assert ocr_api_client.get("/projects/1").json()["ocr_run_count"] == 0


def test_job_api_rejects_invalid_mask_geometry(ocr_api_client):
    response = ocr_api_client.post("/ocr/projects/1/jobs", json={
        "upload_id": "unused", "config": {"page_masks": {"default_mask": {
            "exclude": [{"x0": .8, "y0": 0, "x1": .2, "y1": 1}],
        }}},
    })
    assert response.status_code == 422
    assert ocr_jobs.runtime_gate.snapshot()["runtime_state"] == "idle"


def test_failed_thread_start_releases_runtime(ocr_api_client, monkeypatch):
    class FailingThread:
        def __init__(self, *args, **kwargs):
            pass

        def start(self):
            raise RuntimeError("thread start failed")

    monkeypatch.setattr(ocr_jobs, "Thread", FailingThread)
    upload = _register_upload()
    with pytest.raises(RuntimeError, match="thread start failed"):
        ocr_api_client.post("/ocr/projects/1/jobs", json={"upload_id": upload.upload_id, "config": {}})
    assert ocr_jobs.runtime_gate.snapshot()["runtime_state"] == "idle"


def test_transcript_endpoint_requires_success_and_existing_file(ocr_api_client, tmp_path: Path):
    job = ocr_routes.job_store.create_job(project_id=1, upload_id="upload-1")

    not_done = ocr_api_client.get(f"/ocr/jobs/{job.job_id}/transcript")
    assert not_done.status_code == 409

    transcript = tmp_path / "transcript.txt"
    transcript.write_text("line 1\nline 2", encoding="utf-8")
    ocr_routes.job_store.update_job(
        job.job_id,
        status="succeeded",
        phase="completed",
        progress=100,
        finished_at=datetime.now(timezone.utc),
        transcript_path=str(transcript),
    )

    done = ocr_api_client.get(f"/ocr/jobs/{job.job_id}/transcript")
    assert done.status_code == 200
    assert done.json()["transcript"] == "line 1\nline 2"

    ocr_routes.job_store.update_job(job.job_id, transcript_path=str(tmp_path / "missing.txt"))
    missing_file = ocr_api_client.get(f"/ocr/jobs/{job.job_id}/transcript")
    assert missing_file.status_code == 404
