"""Bounded, process-local counters for synchronous PDF download requests."""
from threading import Lock
from time import monotonic

from backend.exporting.common import ExportError


class ExportProgressStore:
    """Retain immutable progress snapshots without storing PDFs or starting workers."""

    def __init__(self, limit=128, retention_seconds=900):
        """Create a bounded registry; completed records expire after the retention period."""
        self._lock = Lock()
        self._entries = {}
        self._limit = limit
        self._retention_seconds = retention_seconds

    def _prune_locked(self):
        """Expire terminal records while retaining active requests until they finish."""
        now = monotonic()
        for key, entry in list(self._entries.items()):
            if entry["status"] != "running" and now - entry["updated_at"] > self._retention_seconds:
                del self._entries[key]

    def start(self, progress_id, project_id, total_pages):
        """Reserve a unique request ID, rejecting duplicate or excessive requests."""
        with self._lock:
            self._prune_locked()
            if progress_id in self._entries:
                raise ExportError(409, "This PDF export request has already started. Please retry with a new request.")
            if len(self._entries) >= self._limit:
                # Discard the oldest finished request before refusing a new one.
                terminal = [key for key, entry in self._entries.items() if entry["status"] != "running"]
                if not terminal:
                    raise ExportError(429, "Too many PDF exports are running. Wait for an export to finish.")
                del self._entries[min(terminal, key=lambda key: self._entries[key]["updated_at"])]
            self._entries[progress_id] = dict(project_id=project_id, status="running", phase="preparing",
                                              completed_pages=0, total_pages=total_pages, error="", updated_at=monotonic())

    def update(self, progress_id, phase, completed_pages, total_pages):
        """Publish a nondecreasing constructed-page count and the current render phase."""
        with self._lock:
            entry = self._entries.get(progress_id)
            if entry is None or entry["status"] != "running":
                return
            entry.update(phase=phase, completed_pages=max(entry["completed_pages"], min(completed_pages, total_pages)),
                         total_pages=total_pages, updated_at=monotonic())

    def finish(self, progress_id, error=""):
        """Mark rendering as successful or failed, preserving the last real page count."""
        with self._lock:
            entry = self._entries.get(progress_id)
            if entry is not None:
                entry.update(status="failed" if error else "succeeded", phase="failed" if error else "completed",
                             error=error, updated_at=monotonic())

    def get(self, progress_id, project_id):
        """Return a detached public snapshot only for the requested project."""
        with self._lock:
            self._prune_locked()
            entry = self._entries.get(progress_id)
            if entry is None or entry["project_id"] != project_id:
                return None
            return {key: value for key, value in entry.items() if key not in ("project_id", "updated_at")}


export_progress = ExportProgressStore()
