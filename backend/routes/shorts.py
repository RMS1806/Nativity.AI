"""
Shorts API: cut short clips from a finished video or a raw upload, list and delete them.
"""

from urllib.parse import unquote

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field

from dependencies import get_current_user_id
from models import TERMINAL_STATUSES
from routes.video import assert_file_key_owned, display_names, get_owned_job, project_title
from services.db_service import db_service
from services.job_service import job_service
from services.s3_service import s3_service
from tasks import run_shorts_generation

router = APIRouter(prefix="/api/shorts", tags=["Shorts"])


class GenerateShortsRequest(BaseModel):
    source_job_id: str
    target_count: int = Field(default=5, ge=1, le=10)


class RenameShortRequest(BaseModel):
    title: str = Field(max_length=200)


MAX_TITLE_LENGTH = 120


class GenerateShortsFromUploadRequest(BaseModel):
    file_key: str
    target_count: int = Field(default=5, ge=1, le=10)


@router.post("/generate")
def generate_shorts(req: GenerateShortsRequest, background: BackgroundTasks,
                    user_id: str = Depends(get_current_user_id)):
    """Cut Shorts from a completed localization (from its dubbed output)."""
    source = get_owned_job(req.source_job_id, user_id)
    if source.get("status") != "complete":
        raise HTTPException(status_code=400, detail="The video is not finished processing yet.")
    video_key = source.get("output_s3_key") or source.get("output_url")
    if not video_key or source.get("job_type") == "audio_dub":
        raise HTTPException(status_code=400, detail="This job has no video to cut Shorts from.")
    run_id = _start_run(background, req.source_job_id, user_id, video_key, req.target_count)
    return {"success": True, "source_job_id": req.source_job_id, "run_id": run_id,
            "message": f"Generating up to {req.target_count} shorts in the background"}


@router.post("/generate-from-upload")
def generate_shorts_from_upload(req: GenerateShortsFromUploadRequest, background: BackgroundTasks,
                                user_id: str = Depends(get_current_user_id)):
    """Cut Shorts straight from a raw upload, no localization needed."""
    assert_file_key_owned(req.file_key, user_id)
    # A completed 'raw_upload' job gives the Shorts page a source name to show.
    job_id = job_service.create_job(user_id, req.file_key, "original", "raw_upload")
    job_service.complete_job(job_id, output_s3_key=req.file_key, results={})
    run_id = _start_run(background, job_id, user_id, req.file_key, req.target_count)
    return {"success": True, "source_job_id": job_id, "run_id": run_id, "file_key": req.file_key,
            "message": f"Generating up to {req.target_count} shorts in the background"}


def _start_run(background: BackgroundTasks, source_job_id: str, user_id: str, video_key: str, target_count: int) -> str:
    """A Shorts run is a job of its own ('shorts'), so it has progress, crash detection and a failure message."""
    run_id = job_service.create_job(user_id, video_key, "original", "shorts", source_job_id=source_job_id)
    background.add_task(run_shorts_generation, run_id, source_job_id, user_id, video_key, target_count)
    return run_id


def _run_response(row: dict, user_id: str) -> dict:
    source_id = row.get("short_id")
    source = db_service.get_job(source_id) if source_id else None
    title = None
    if source:
        title = project_title(source, display_names(user_id, [source.get("input_file")]))
    if not title:   # no name given: the uploaded file's name
        key = (source or row).get("input_file") or ""
        title = unquote(key.rsplit("/", 1)[-1]) or "Untitled video"
    return {
        "run_id": row["job_id"],
        "source_job_id": source_id,
        "source_title": title,
        "status": row.get("status"),
        "progress": row.get("progress") or 0,
        "message": row.get("message") or "",
        "error": row.get("error_message"),
        "created_at": row.get("created_at"),
    }


@router.get("/runs")
def list_runs(user_id: str = Depends(get_current_user_id)):
    """Shorts being cut right now, and runs that failed (until retried or dismissed)."""
    runs = []
    for row in db_service.get_shorts_runs(user_id):
        row = job_service.get_job(row["job_id"]) or row      # marks a crashed run as failed
        if row.get("status") != "complete":
            runs.append(_run_response(row, user_id))
    return {"runs": runs}


def _owned_run(run_id: str, user_id: str) -> dict:
    row = job_service.get_job(run_id)
    if not row or row.get("user_id") != user_id or row.get("job_type") != "shorts":
        raise HTTPException(status_code=404, detail="Not found")
    return row


@router.post("/runs/{run_id}/retry")
def retry_run(run_id: str, background: BackgroundTasks, user_id: str = Depends(get_current_user_id)):
    """Start a failed run again from the same video."""
    row = _owned_run(run_id, user_id)
    if row.get("status") != "failed":
        raise HTTPException(status_code=400, detail="This run has not failed.")
    db_service.delete_job(user_id, run_id)
    new_id = _start_run(background, row["short_id"], user_id, row["input_file"], 5)
    return {"run_id": new_id, "source_job_id": row["short_id"]}


@router.delete("/runs/{run_id}")
def dismiss_run(run_id: str, user_id: str = Depends(get_current_user_id)):
    """Hide a failed run. A run that is still going cannot be dismissed."""
    row = _owned_run(run_id, user_id)
    if row.get("status") not in [s.value for s in TERMINAL_STATUSES]:
        raise HTTPException(status_code=400, detail="These Shorts are still being cut.")
    db_service.delete_job(user_id, run_id)
    return {"success": True}


@router.get("/sources")
def list_sources(user_id: str = Depends(get_current_user_id)):
    sources = db_service.get_user_shorts_sources(user_id)
    return {"success": True, "sources": sources, "count": len(sources)}


@router.get("/source/{source_job_id}")
def list_shorts_for_source(source_job_id: str, user_id: str = Depends(get_current_user_id)):
    shorts = db_service.get_shorts_for_source(source_job_id, user_id)
    for short in shorts:
        short["clip_url"] = s3_service.download_url(short.get("s3_key"))
    return {"success": True, "shorts": shorts, "count": len(shorts)}


@router.patch("/{short_id}")
def rename_short(short_id: str, req: RenameShortRequest, user_id: str = Depends(get_current_user_id)):
    """Rename a Short. Dubs made from it pick up the new name too."""
    title = " ".join(req.title.split())[:MAX_TITLE_LENGTH]
    if not title:
        raise HTTPException(status_code=400, detail="Give the Short a name.")
    if not db_service.rename_short(short_id, user_id, title):
        raise HTTPException(status_code=404, detail="Short not found")
    return {"short_id": short_id, "title": title}


@router.delete("/{short_id}")
def delete_short(short_id: str, user_id: str = Depends(get_current_user_id)):
    short = db_service.delete_short(short_id, user_id)
    if not short:
        raise HTTPException(status_code=404, detail="Short not found")
    s3_service.delete_file(short.get("s3_key"))
    return {"success": True}
