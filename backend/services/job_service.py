"""
Job lifecycle on top of the database: create, progress, heartbeat, complete,
fail, and the stale-job check.

A running pipeline keeps a heartbeat (updated_at bumped every
HEARTBEAT_INTERVAL_S). If a job stops heartbeating for STALE_AFTER_S the
process running it died (Render restart, OOM kill), so the job is marked
failed instead of leaving the user waiting forever.
"""

import json
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from models import JobStatus, TERMINAL_STATUSES
from services.db_service import db_service
from services.s3_service import s3_service

HEARTBEAT_INTERVAL_S = 30
STALE_AFTER_S = 5 * 60


def _parse_time(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def loads_json(value, default):
    if not value:
        return default
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except (json.JSONDecodeError, TypeError):
        return default


class JobService:

    def __init__(self, db=db_service, storage=s3_service):
        self.db = db
        self.storage = storage

    # ── Writes ───────────────────────────────────────────────────────────────

    def create_job(self, user_id: str, input_file: str, target_language: str, job_type: str = "localization",
                   source_job_id: Optional[str] = None) -> str:
        job_id = str(uuid.uuid4())
        self.db.create_job(job_id, user_id, input_file, target_language, job_type,
                           "Job created, waiting to start...", source_job_id=source_job_id)
        return job_id

    def update(self, job_id: str, status: Optional[JobStatus] = None, progress: Optional[int] = None,
               message: Optional[str] = None) -> None:
        """Progress update. Never raises: a DB hiccup must not kill a running pipeline."""
        try:
            self.db.update_progress(job_id, status.value if status else None, progress, message)
        except Exception as err:
            print(f"[Job {job_id[:8]}] progress update failed: {err}")

    def fail_job(self, job_id: str, error: str) -> None:
        try:
            self.db.fail_job(job_id, f"Processing failed: {error}", error)
        except Exception as err:
            print(f"[Job {job_id[:8]}] could not record failure: {err}")

    def complete_job(self, job_id: str, **kwargs) -> None:
        self.db.complete_job(job_id, **kwargs)

    @contextmanager
    def heartbeat(self, job_id: str, interval_s: float = HEARTBEAT_INTERVAL_S):
        """Keep the job's updated_at fresh while the body runs."""
        stop = threading.Event()

        def beat():
            while not stop.wait(interval_s):
                try:
                    self.db.touch(job_id)
                except Exception as err:
                    print(f"[Job {job_id[:8]}] heartbeat failed: {err}")

        thread = threading.Thread(target=beat, daemon=True)
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join(timeout=5)

    # ── Reads ────────────────────────────────────────────────────────────────

    def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        """The job row, after marking it failed if its pipeline has stopped heartbeating."""
        row = self.db.get_job(job_id)
        waiting = [s.value for s in TERMINAL_STATUSES] + [JobStatus.REVIEW.value]   # nothing is running
        if not row or row.get("status") in waiting:
            return row
        updated = _parse_time(row.get("updated_at")) or _parse_time(row.get("created_at"))
        if updated and (datetime.now(timezone.utc) - updated).total_seconds() > STALE_AFTER_S:
            error = "The server restarted or ran out of memory while processing. Please try again."
            self.fail_job(job_id, error)
            row.update(status=JobStatus.FAILED.value, message=f"Processing failed: {error}", error_message=error)
        return row

    def job_response(self, row: Dict[str, Any]) -> Dict[str, Any]:
        """Shape a job row for the API, adding results (with fresh URLs) once complete."""
        response = {
            "job_id": row["job_id"],
            "status": row.get("status", "pending"),
            "progress": row.get("progress") or 0,
            "message": row.get("message") or "",
            "input_file": row.get("input_file") or "",
            "target_language": row.get("target_language") or "",
            "job_type": row.get("job_type") or "localization",
            "error": row.get("error_message"),
            "created_at": row.get("created_at"),
            "input_url": self.storage.download_url(row.get("input_file")),
        }
        if response["status"] == JobStatus.COMPLETE.value:
            response["results"] = self.results(row)
        elif response["status"] == JobStatus.REVIEW.value:
            report = loads_json(row.get("cultural_report"), {})
            response["review"] = {
                "segments": loads_json(row.get("draft_segments"), []),
                "source_language": report.get("source_language"),
                "source_unsure": bool(report.get("source_unsure")),
            }
        return response

    def results(self, row: Dict[str, Any]) -> Dict[str, Any]:
        segments = loads_json(row.get("draft_segments"), [])
        cultural_report = loads_json(row.get("cultural_report"), {})
        cultural_analysis = loads_json(row.get("cultural_analysis"), [])
        url = self.storage.download_url
        output_url = url(row.get("output_s3_key") or row.get("output_url"))
        dub_url = url(row.get("dub_audio_s3_key"))
        return {
            "output_url": output_url,
            "whatsapp_url": url(row.get("whatsapp_url")),
            "dub_audio_url": dub_url,
            "subtitle_url": url(row.get("subtitle_s3_key")),
            "file_size_mb": float(row["file_size_mb"]) if row.get("file_size_mb") is not None else None,
            "segments_count": row.get("segments_count"),
            "words_localized": row.get("words_localized"),
            "cultural_report": cultural_report,
            "segments": segments,
            "cultural_analysis": cultural_analysis,
            "analysis": {"segments": segments, "cultural_report": cultural_report,
                         "cultural_analysis": cultural_analysis},
            "is_audio_only": row.get("job_type") == "audio_dub",
        }


job_service = JobService()
