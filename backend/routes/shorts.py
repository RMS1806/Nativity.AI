"""
Shorts API: cut short clips from a finished video or a raw upload, list and delete them.
"""

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field

from dependencies import get_current_user_id
from routes.video import assert_file_key_owned, get_owned_job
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
    background.add_task(run_shorts_generation, req.source_job_id, user_id, video_key, req.target_count)
    return {"success": True, "source_job_id": req.source_job_id,
            "message": f"Generating up to {req.target_count} shorts in the background"}


@router.post("/generate-from-upload")
def generate_shorts_from_upload(req: GenerateShortsFromUploadRequest, background: BackgroundTasks,
                                user_id: str = Depends(get_current_user_id)):
    """Cut Shorts straight from a raw upload, no localization needed."""
    assert_file_key_owned(req.file_key, user_id)
    # A completed 'raw_upload' job gives the Shorts page a source name to show.
    job_id = job_service.create_job(user_id, req.file_key, "original", "raw_upload")
    job_service.complete_job(job_id, output_s3_key=req.file_key, results={})
    background.add_task(run_shorts_generation, job_id, user_id, req.file_key, req.target_count)
    return {"success": True, "source_job_id": job_id, "file_key": req.file_key,
            "message": f"Generating up to {req.target_count} shorts in the background"}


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
