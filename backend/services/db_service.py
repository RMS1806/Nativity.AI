"""
PostgreSQL storage for jobs (`videos` table) and Shorts (`shorts` table).
Schema: scripts/schema.sql. JSON columns are TEXT holding json.dumps(...).
"""

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from psycopg2.extras import RealDictCursor
from psycopg2.pool import ThreadedConnectionPool

from config import settings


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _json_or_none(value) -> Optional[str]:
    return json.dumps(value) if value else None


class DBService:

    def __init__(self):
        self._pool: Optional[ThreadedConnectionPool] = None

    def is_configured(self) -> bool:
        return bool(settings.DATABASE_URL)

    def _get_pool(self) -> ThreadedConnectionPool:
        if self._pool is None:
            if not settings.DATABASE_URL:
                raise RuntimeError("DATABASE_URL not configured")
            self._pool = ThreadedConnectionPool(minconn=1, maxconn=10, dsn=settings.DATABASE_URL)
        return self._pool

    def _execute(self, query: str, params=(), *, fetch: Optional[str] = None):
        """Run one statement. fetch: None, 'one' or 'all'. Returns (rows, rowcount)."""
        pool = self._get_pool()
        conn = pool.getconn()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(query, params)
                result = cur.fetchone() if fetch == "one" else cur.fetchall() if fetch == "all" else None
                rowcount = cur.rowcount
            conn.commit()
            return result, rowcount
        except Exception:
            conn.rollback()
            raise
        finally:
            pool.putconn(conn)

    # ── Jobs ─────────────────────────────────────────────────────────────────

    def create_job(self, job_id: str, user_id: str, input_file: str, target_language: str,
                   job_type: str = "localization", message: str = "", source_job_id: Optional[str] = None) -> None:
        now = utc_now()
        self._execute(
            """
            INSERT INTO videos (job_id, user_id, input_file, target_language, job_type,
                                status, progress, message, short_id, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, 'pending', 0, %s, %s, %s, %s)
            """,
            (job_id, user_id, input_file, target_language, job_type, message, source_job_id, now, now),
        )

    def update_progress(self, job_id: str, status: Optional[str], progress: Optional[int],
                        message: Optional[str]) -> None:
        """Update whichever of status / progress / message is given, and bump updated_at."""
        self._execute(
            """
            UPDATE videos SET
                status     = COALESCE(%s, status),
                progress   = COALESCE(%s, progress),
                message    = COALESCE(%s, message),
                updated_at = %s
            WHERE job_id = %s
            """,
            (status, progress, message, utc_now(), job_id),
        )

    def touch(self, job_id: str) -> None:
        """Heartbeat: mark the job as still alive."""
        self._execute("UPDATE videos SET updated_at = %s WHERE job_id = %s", (utc_now(), job_id))

    def fail_job(self, job_id: str, message: str, error: str) -> None:
        self._execute(
            "UPDATE videos SET status = 'failed', message = %s, error_message = %s, updated_at = %s WHERE job_id = %s",
            (message, error, utc_now(), job_id),
        )

    def complete_job(self, job_id: str, *, output_s3_key: Optional[str], results: Dict[str, Any],
                     whatsapp_s3_key: Optional[str] = None, subtitle_s3_key: Optional[str] = None,
                     dub_audio_s3_key: Optional[str] = None, file_size_mb: Optional[float] = None) -> None:
        self._execute(
            """
            UPDATE videos SET
                status = 'complete', progress = 100, message = %s, error_message = NULL,
                output_url = %s, output_s3_key = %s, whatsapp_url = %s, subtitle_s3_key = %s,
                dub_audio_s3_key = %s, file_size_mb = %s, segments_count = %s, words_localized = %s,
                cultural_report = %s, cultural_analysis = %s, draft_segments = %s, updated_at = %s
            WHERE job_id = %s
            """,
            (
                "Processing complete! Your output is ready.",
                output_s3_key, output_s3_key, whatsapp_s3_key, subtitle_s3_key,
                dub_audio_s3_key,
                float(file_size_mb) if file_size_mb is not None else None,
                results.get("segments_count"), results.get("words_localized"),
                _json_or_none(results.get("cultural_report")),
                _json_or_none(results.get("cultural_analysis")),
                _json_or_none(results.get("segments")),
                utc_now(), job_id,
            ),
        )

    def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        row, _ = self._execute("SELECT * FROM videos WHERE job_id = %s", (job_id,), fetch="one")
        return dict(row) if row else None

    def get_user_history(self, user_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        """A user's localization and audio-dub jobs, newest first."""
        rows, _ = self._execute(
            """
            SELECT * FROM videos
            WHERE user_id = %s
              AND COALESCE(job_type, 'localization') IN ('localization', 'audio_dub')
            ORDER BY created_at DESC
            LIMIT %s
            """,
            (user_id, limit),
            fetch="all",
        )
        return [dict(r) for r in rows or []]

    def save_for_review(self, job_id: str, segments: list, cultural_report, cultural_analysis) -> None:
        """Pause a job after translation: the draft script waits for the creator."""
        self._execute(
            """
            UPDATE videos SET status = 'review', progress = 45,
                message = 'The script is ready for you to check.',
                draft_segments = %s, cultural_report = %s, cultural_analysis = %s, updated_at = %s
            WHERE job_id = %s
            """,
            (_json_or_none(segments), _json_or_none(cultural_report), _json_or_none(cultural_analysis),
             utc_now(), job_id),
        )

    def approve_script(self, job_id: str, segments: list) -> None:
        """The creator's checked script; the job continues from voicing."""
        self._execute(
            """
            UPDATE videos SET status = 'pending', progress = 45, message = 'Generating the voice...',
                approved_segments = %s, updated_at = %s
            WHERE job_id = %s
            """,
            (_json_or_none(segments), utc_now(), job_id),
        )

    def set_whatsapp_key(self, job_id: str, key: str) -> None:
        self._execute("UPDATE videos SET whatsapp_url = %s WHERE job_id = %s", (key, job_id))

    def rename_job(self, user_id: str, job_id: str, display_name: Optional[str]) -> bool:
        """Set (or clear, with None) the name shown for a job. Only the display name changes."""
        _, rowcount = self._execute(
            "UPDATE videos SET display_name = %s WHERE user_id = %s AND job_id = %s",
            (display_name, user_id, job_id),
        )
        return rowcount > 0

    def delete_job(self, user_id: str, job_id: str) -> Optional[Dict[str, Any]]:
        """Delete a job owned by user_id. Returns the deleted row (for file cleanup) or None."""
        row, _ = self._execute(
            "DELETE FROM videos WHERE user_id = %s AND job_id = %s RETURNING *",
            (user_id, job_id),
            fetch="one",
        )
        return dict(row) if row else None

    # ── Shorts ───────────────────────────────────────────────────────────────

    def create_short(self, short_id: str, source_job_id: str, user_id: str, title: str,
                     start_time_s: float, end_time_s: float, s3_key: str, description: str = "") -> None:
        now = utc_now()
        self._execute(
            """
            INSERT INTO shorts (short_id, source_job_id, user_id, title, start_time_s, end_time_s,
                                s3_key, status, description, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'ready', %s, %s, %s)
            ON CONFLICT (short_id) DO NOTHING
            """,
            (short_id, source_job_id, user_id, title, start_time_s, end_time_s, s3_key, description, now, now),
        )

    def get_shorts_for_source(self, source_job_id: str, user_id: str) -> List[Dict[str, Any]]:
        rows, _ = self._execute(
            "SELECT * FROM shorts WHERE source_job_id = %s AND user_id = %s ORDER BY start_time_s ASC",
            (source_job_id, user_id),
            fetch="all",
        )
        return [dict(r) for r in rows or []]

    def get_shorts_runs(self, user_id: str) -> List[Dict[str, Any]]:
        """The user's Shorts runs that are still going or failed (finished ones show as clips)."""
        rows, _ = self._execute(
            """
            SELECT * FROM videos
            WHERE user_id = %s AND job_type = 'shorts' AND status <> 'complete'
            ORDER BY created_at DESC
            """,
            (user_id,),
            fetch="all",
        )
        return [dict(r) for r in rows or []]

    def get_user_shorts_sources(self, user_id: str) -> List[Dict[str, Any]]:
        """Source videos that have at least one Short, with the video's file name and language."""
        rows, _ = self._execute(
            """
            SELECT s.source_job_id, v.input_file, v.display_name, v.target_language,
                   COUNT(s.short_id) AS shorts_count, MAX(s.created_at) AS last_created_at
            FROM shorts s
            LEFT JOIN videos v ON v.job_id = s.source_job_id
            WHERE s.user_id = %s
            GROUP BY s.source_job_id, v.input_file, v.display_name, v.target_language
            ORDER BY last_created_at DESC
            """,
            (user_id,),
            fetch="all",
        )
        return [dict(r) for r in rows or []]

    def short_titles(self, user_id: str, s3_keys: List[str]) -> Dict[str, str]:
        """Titles of the user's Shorts by storage key (to name dubs made from a Short)."""
        if not s3_keys:
            return {}
        rows, _ = self._execute(
            "SELECT s3_key, title FROM shorts WHERE user_id = %s AND s3_key = ANY(%s)",
            (user_id, list(s3_keys)),
            fetch="all",
        )
        return {r["s3_key"]: r["title"] for r in rows or [] if r.get("title")}

    def user_owns_short_key(self, s3_key: str, user_id: str) -> bool:
        row, _ = self._execute(
            "SELECT 1 AS ok FROM shorts WHERE s3_key = %s AND user_id = %s", (s3_key, user_id), fetch="one",
        )
        return bool(row)

    def rename_short(self, short_id: str, user_id: str, title: str) -> bool:
        _, rowcount = self._execute(
            "UPDATE shorts SET title = %s, updated_at = %s WHERE short_id = %s AND user_id = %s",
            (title, utc_now(), short_id, user_id),
        )
        return rowcount > 0

    def delete_short(self, short_id: str, user_id: str) -> Optional[Dict[str, Any]]:
        row, _ = self._execute(
            "DELETE FROM shorts WHERE short_id = %s AND user_id = %s RETURNING *",
            (short_id, user_id),
            fetch="one",
        )
        return dict(row) if row else None

    def delete_shorts_for_source(self, source_job_id: str, user_id: str) -> List[Dict[str, Any]]:
        rows, _ = self._execute(
            "DELETE FROM shorts WHERE source_job_id = %s AND user_id = %s RETURNING *",
            (source_job_id, user_id),
            fetch="all",
        )
        return [dict(r) for r in rows or []]


db_service = DBService()
