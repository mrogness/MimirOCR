"""HTTP adapters for PDF and training-data exports."""
from collections.abc import Iterator
from io import BytesIO
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from backend.api.deps import get_db
from backend.api.schemas import ExportPdfRequest, ExportProgressRead
from backend.exporting.common import ExportArtifact, ExportError
from backend.exporting.pdf import build_pdf, ensure_pdf_dependency
from backend.exporting.training_data import build_training_data
from backend.persistence import repository
from backend.services.export_progress import export_progress


router = APIRouter(prefix="/export", tags=["export"])


def _download_chunks(buffer: BytesIO) -> Iterator[bytes]:
    """Transfer binary exports in bounded blocks rather than newline-delimited fragments."""
    try:
        while chunk := buffer.read(256 * 1024):
            yield chunk
    finally:
        buffer.close()


def _response(artifact: ExportArtifact) -> StreamingResponse:
    """Stream an export buffer with its media type and attachment filename."""
    # HTTP headers use Latin-1. Supply the full Unicode name using RFC 5987,
    # which the frontend already prefers, alongside an ASCII fallback.
    fallback = artifact.filename.encode("ascii", errors="ignore").decode("ascii") or "export.pdf"
    disposition = f'attachment; filename="{fallback}"'
    if fallback != artifact.filename:
        disposition += "; filename*=UTF-8''" + quote(artifact.filename, safe="")
    # Iterating BytesIO directly reads binary data by newline, causing a thread
    # handoff and HTTP body send for every tiny fragment in compressed PDFs.
    size = artifact.buffer.getbuffer().nbytes - artifact.buffer.tell()
    return StreamingResponse(
        _download_chunks(artifact.buffer),
        media_type=artifact.media_type,
        headers={"Content-Disposition": disposition, "Content-Length": str(size)},
    )


def _pdf_response(project_id: int, request: ExportPdfRequest, db: Session, progress_id: UUID | None = None) -> StreamingResponse:
    """Load a project's persisted pages and render its PDF export.

    Check the rendering dependency before querying, report missing projects as HTTP 404, and
    translate ExportError into the corresponding HTTP error.
    """
    tracking = False
    ticket = str(progress_id) if progress_id else None
    try:
        # Preserve the existing dependency check before querying the project.
        ensure_pdf_dependency()
        project = repository.get_project(db, project_id=project_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
        pages = repository.list_project_pages(db, project_id=project_id)
        if ticket:
            if request.layout_mode != "original-overlay":
                raise ExportError(422, "Page progress is available for Original PDF + transcription exports.")
            total = len(pages) * (2 if request.spread_mode == "split-spread" else 1)
            export_progress.start(ticket, project_id, total)
            tracking = True

        def on_progress(phase, completed, total):
            """Publish checkpoints from the current synchronous renderer to its counter."""
            export_progress.update(ticket, phase, completed, total)

        artifact = build_pdf(str(project.name or ""), pages, request, source_pdf_path=project.source_pdf_path,
                             on_progress=on_progress if tracking else None)
        if tracking:
            export_progress.finish(ticket)
        return _response(artifact)
    except ExportError as exc:
        if tracking:
            export_progress.finish(ticket, exc.detail)
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post("/projects/{project_id}/pdf")
def export_project_pdf_post(
    project_id: int,
    request: ExportPdfRequest,
    db: Session = Depends(get_db),
    progress_id: UUID | None = None,
) -> StreamingResponse:
    """Download a project PDF using layout and normalization options from the JSON request
    body.
    """
    return _pdf_response(project_id, request, db, progress_id)


@router.get("/projects/{project_id}/pdf")
def export_project_pdf_get(
    project_id: int,
    request: ExportPdfRequest = Depends(),
    db: Session = Depends(get_db),
    progress_id: UUID | None = None,
) -> StreamingResponse:
    """Download a project PDF using export options supplied as query parameters."""
    return _pdf_response(project_id, request, db, progress_id)


@router.get("/projects/{project_id}/pdf/progress/{progress_id}", response_model=ExportProgressRead)
def get_pdf_export_progress(project_id: int, progress_id: UUID) -> ExportProgressRead:
    """Read an ephemeral counter while the separate PDF download request is still running."""
    snapshot = export_progress.get(str(progress_id), project_id)
    if snapshot is None:
        raise HTTPException(status_code=404, detail="PDF export progress is not available.")
    return ExportProgressRead(**snapshot)


@router.get("/projects/{project_id}/training-data")
def export_project_training_data(project_id: int, db: Session = Depends(get_db)) -> StreamingResponse:
    """Download a ZIP of eligible line crops and transcriptions.

    Return HTTP 404 for a missing project and translate archive-generation failures into
    their declared HTTP status.
    """
    project = repository.get_project(db, project_id=project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    pages = repository.list_project_pages(db, project_id=project_id)
    try:
        return _response(build_training_data(project_id, str(project.name or ""), pages))
    except ExportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
