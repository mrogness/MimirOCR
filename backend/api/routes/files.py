"""Upload source PDFs and analyze scan resolution before OCR job submission."""
import asyncio
from collections.abc import Iterator
from contextlib import suppress
from pathlib import Path
import shutil
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from typing_extensions import Annotated
from fastapi.params import File
from sqlalchemy.orm import Session

from backend.persistence import repository
from backend.api.deps import get_db
from backend.api.schemas import PdfDpiAnalysisResponse, UploadedPdfResponse
from backend.services.job_store import job_store
from backend.runtime.paths import get_output_dir, get_temp_dir, get_uploads_dir
from backend.services.pdf_dpi import PdfDpiAnalysisError, analyze_pdf_dpi
from backend.runtime.gate import runtime_gate

router = APIRouter(prefix="/files", tags=["files"])


def _reserve_pdf_replacement(project_id: int) -> Iterator[None]:
    """Prevent a replacement from deleting a PDF or output while OCR owns the runtime."""
    reservation = runtime_gate.try_begin_job(project_id)
    if reservation is None:
        raise HTTPException(status_code=409, detail="Wait for the active OCR run or backend restart before replacing a PDF.")
    try:
        yield
    finally:
        runtime_gate.release_reservation(reservation)


def _validate_pdf(data: bytes) -> None:
    """Reject invalid, empty, or locked replacements before changing the saved project."""
    import pymupdf

    try:
        with pymupdf.open(stream=data, filetype="pdf") as document:
            if not document.is_pdf or document.needs_pass or not document.page_count:
                raise ValueError("PDF must be unlocked and contain pages")
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Choose a valid, unlocked PDF containing at least one page.") from exc


def _cleanup_project_artifacts(project_id: int, source_pdf_path: str) -> None:
    """Remove a replaced dataset's output, temporary crops, and previous uploaded PDF.

    Directory matching respects complete project IDs so similarly numbered projects are
    preserved. Cleanup tolerates missing files and best-effort deletion failures.
    """
    output_root = get_output_dir()
    candidate_output_dirs = [output_root / str(project_id), output_root / f"project{project_id}"]
    for output_dir in candidate_output_dirs:
        if output_dir.exists():
            shutil.rmtree(output_dir, ignore_errors=True)

    tmp_root = get_temp_dir()
    if tmp_root.exists():
        for child in tmp_root.iterdir():
            if not child.is_dir():
                continue

            name = child.name
            # Match the whole ID, including only the supported underscore suffix.
            if name in (f"project_{project_id}", f"project{project_id}") or name.startswith(
                (f"project_{project_id}_", f"project{project_id}_")
            ):
                shutil.rmtree(child, ignore_errors=True)

        lines_root = tmp_root / "lines"
        if lines_root.exists() and lines_root.is_dir():
            for child in lines_root.iterdir():
                if not child.is_dir():
                    continue

                name = child.name
                if (
                    name.startswith(f"{project_id}_page_")
                    or name.startswith(f"project{project_id}_page_")
                    or name.startswith(f"project_{project_id}_page_")
                ):
                    shutil.rmtree(child, ignore_errors=True)

    if source_pdf_path:
        source_path = Path(source_pdf_path)
        try:
            if source_path.exists() and source_path.is_file() and source_path.parent.name == "uploads":
                source_path.unlink(missing_ok=True)
        except OSError:
            pass


@router.post("/analyze-pdf-dpi", response_model=PdfDpiAnalysisResponse)
async def analyze_uploaded_pdf_dpi(
    file: Annotated[UploadFile, File(description="A PDF file to analyze without storing")],
) -> PdfDpiAnalysisResponse:
    """Estimate scan resolution from an uploaded PDF without persisting the file.

    Reject non-PDF content types and invalid PDF data with HTTP 400. Run the CPU-bound
    analysis in a thread so it does not block the async request loop.
    """
    if file.content_type != "application/pdf":
        raise HTTPException(status_code=400, detail="Only PDF files allowed")

    safe_name = Path(file.filename or "document.pdf").name
    pdf_bytes = await file.read()
    try:
        return await asyncio.to_thread(analyze_pdf_dpi, pdf_bytes, safe_name)
    except PdfDpiAnalysisError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/projects/{project_id}/upload-pdf", response_model=UploadedPdfResponse)
async def upload_pdf_for_project(
    project_id: int,
    file: Annotated[UploadFile, File(description="A PDF file")],
    db: Session = Depends(get_db),
    reservation: None = Depends(_reserve_pdf_replacement),
) -> UploadedPdfResponse:
    """Store a replacement PDF, clear the previous OCR dataset, and return an upload token.

    Read and write the replacement before clearing persisted pages, job records, and old
    artifacts. A read or file-write failure preserves the previous dataset; errors later in
    the replacement sequence can still propagate. The token identifies the stored file for a
    subsequent OCR job.
    """
    project = repository.get_project(db, project_id=project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    if file.content_type != "application/pdf":
        raise HTTPException(status_code=400, detail="Only PDF files allowed")

    # Read and save the replacement before changing the existing project dataset.
    # A failed read, directory creation, or write must preserve prior corrections.
    pdf_bytes = await file.read()
    _validate_pdf(pdf_bytes)
    upload_dir = get_uploads_dir()
    upload_dir.mkdir(parents=True, exist_ok=True)

    safe_name = Path(file.filename or "document.pdf").name
    stored_name = f"{project_id}_{uuid4()}_{safe_name}"
    out_path = upload_dir / stored_name

    try:
        out_path.write_bytes(pdf_bytes)
    except OSError:
        # A failed write can leave an incomplete file behind.
        with suppress(OSError):
            out_path.unlink(missing_ok=True)
        raise

    previous_source_path = project.source_pdf_path or ""
    # A successfully saved upload replaces the project's previous OCR dataset.
    job_store.clear_project_records(project_id)
    repository.replace_project_pages_and_lines(db, project, [])
    project.ocr_last_status = None
    project.ocr_last_elapsed_seconds = None
    db.commit()
    db.refresh(project)
    _cleanup_project_artifacts(project_id, previous_source_path)

    upload_record = job_store.register_upload(
        project_id=project_id,
        filename=safe_name,
        stored_path=str(out_path),
    )

    repository.update_project_source_pdf(
        db,
        project=project,
        source_pdf_name=safe_name,
        source_pdf_path=str(out_path),
    )

    return UploadedPdfResponse(
        upload_id=upload_record.upload_id,
        project_id=project_id,
        filename=safe_name,
        message="Uploaded",
    )
