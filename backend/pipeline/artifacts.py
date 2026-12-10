"""Write per-page text, a combined transcript, and a serialized project snapshot."""
import json
import os
from datetime import datetime

from backend.domain.page import Page
from backend.domain.project import Project
from backend.domain.project_config import ProjectConfig


def export(project: Project, config: ProjectConfig) -> Project:
    """Finalize project outputs after all page-level stages have completed."""
    output_root = os.path.join(config.output_dir, project.id)
    pages_dir = os.path.join(output_root, "pages")
    os.makedirs(pages_dir, exist_ok=True)

    ordered_pages = sorted(project.pages, key=lambda p: p.page_number)

    for page in ordered_pages:
        page_file = os.path.join(pages_dir, f"{page.page_number + 1:04d}.txt")
        with open(page_file, "w", encoding="utf-8") as f:
            f.write(_page_text(page))

    transcript_path = os.path.join(output_root, "transcript.txt")
    with open(transcript_path, "w", encoding="utf-8") as f:
        f.write("\n\n".join(_page_text(page) for page in ordered_pages))

    payload = {
        "project": {
            "id": project.id,
            "name": project.name,
            "source_path": project.source_path,
            "exported_at": datetime.utcnow().isoformat() + "Z",
            "page_count": len(ordered_pages),
            "page_masks": config.ingestion.page_masks.model_dump(mode="json"),
        },
        "pages": [_page_payload(page) for page in ordered_pages],
    }

    json_path = os.path.join(output_root, "project.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    return project


def _page_text(page: Page) -> str:
    """Join a page's lines in source reading order, preferring nonempty corrected text over OCR
    text.
    """
    lines = _ordered_lines(page)
    return "\n".join(line.correct_text or line.ocr_text or "" for line in lines)


def _ordered_lines(page: Page):
    """Sort lines by source-order metadata and then top/left bounding-box coordinates."""
    def _source_order(line):
        """Use an integer reading-order index when present, otherwise sort the line after
        indexed records.
        """
        meta = line.baseline_info if isinstance(line.baseline_info, dict) else {}
        order = meta.get("source_order")
        return order if isinstance(order, int) else 10**9

    return sorted(page.lines, key=lambda l: (_source_order(l), l.bbox['y_min'], l.bbox['x_min']))


def _page_payload(page: Page) -> dict:
    """Serialize page identity, image dimensions, ordered text, average confidence, and line
    payloads for project.json.
    """
    return {
        "id": page.id,
        "page_number": page.page_number,
        "image_path": page.image_path,
        "width": page.width,
        "height": page.height,
        "confidence": page.confidence,
        "segmentation": page.metadata.get("segmentation", {}),
        "text": _page_text(page),
        "lines": [_line_payload(line) for line in _ordered_lines(page)],
    }


def _line_payload(line) -> dict:
    """Serialize a line's crop path, coordinate list, transcription, correction, and confidence
    for artifact export.
    """
    return {
        "id": line.id,
        "text_region": line.baseline_info.get("text_region") if line.baseline_info else None,
        "bbox": [line.bbox['x_min'], line.bbox['y_min'], line.bbox['x_max'], line.bbox['y_max']],
        "image_path": line.image_path,
        "ocr_text": line.ocr_text,
        "correct_text": line.correct_text,
        "confidence": line.confidence,
    }
