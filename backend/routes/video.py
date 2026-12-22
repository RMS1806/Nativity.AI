"""
Video localization API: uploads, starting jobs, polling, history, deletion.
"""

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from config import LANGUAGES
from dependencies import get_current_user_id
from models import JobStatus, LocalizationRequest, ReanalyzeRequest, VideoUploadRequest, VideoUploadResponse
from services.db_service import db_service
from services.gemini_service import gemini_service
from services.job_service import job_service
from services.s3_service import s3_service, safe_filename
import tasks
from services.job_service import loads_json
from tasks import run_after_review, run_audio_localization, run_localization

router = APIRouter(prefix="/api/video", tags=["Video Localization"])


class MetadataRequest(BaseModel):
    job_id: str


class ScriptLine(BaseModel):
    index: int = Field(ge=0)
    translated_text: str = Field(max_length=2000)


class ApproveRequest(BaseModel):
    lines: list[ScriptLine] = Field(default_factory=list, description="Edited lines only")


class RenameRequest(BaseModel):
    # An empty name resets the project to its file name.
    name: str = Field(default="", max_length=200)


MAX_NAME_LENGTH = 120


def assert_file_key_owned(file_key: str, user_id: str) -> None:
    """A user may only process their own uploads and their own Shorts."""
    if file_key.startswith(f"uploads/{safe_filename(user_id)}/"):
        return
    if file_key.startswith("shorts/") and db_service.user_owns_short_key(file_key, user_id):
        return
    raise HTTPException(status_code=403, detail="This file does not belong to you.")


def get_owned_job(job_id: str, user_id: str) -> dict:
    """The job row if it exists and belongs to the user, else 404 (no existence leak)."""
    row = job_service.get_job(job_id)
    if not row or row.get("user_id") != user_id:
        raise HTTPException(status_code=404, detail="Job not found")
    return row


@router.post("/upload-url", response_model=VideoUploadResponse)
def get_upload_url(request: VideoUploadRequest, user_id: str = Depends(get_current_user_id)):
    """Presigned URL so the browser uploads the video straight to R2."""
    if not request.content_type.startswith("video/"):
        raise HTTPException(status_code=400, detail="Only video files can be uploaded.")
    result = s3_service.generate_presigned_upload_url(user_id, request.file_name, request.content_type)
    if "error" in result:
        raise HTTPException(status_code=503, detail=result["error"])
    return result


def _start(request: LocalizationRequest, user_id: str, background: BackgroundTasks,
           job_type: str, runner) -> dict:
    """One job per target language, all from the same upload; they run one after another."""
    assert_file_key_owned(request.file_key, user_id)
    languages = list(dict.fromkeys(l.value for l in (request.target_languages or [request.target_language])))
    job_ids = []
    for language in languages:
        job_id = job_service.create_job(user_id, request.file_key, language, job_type)
        if request.review or request.source_language:
            background.add_task(runner, job_id, user_id, request.file_key, language,
                                request.review, request.source_language)
        else:
            background.add_task(runner, job_id, user_id, request.file_key, language)
        job_ids.append(job_id)
    return {"job_id": job_ids[0], "job_ids": job_ids, "status": "pending",
            "message": "Job started. Poll /api/video/job/{job_id}."}


@router.post("/localize")
def start_localization(request: LocalizationRequest, background: BackgroundTasks,
                       user_id: str = Depends(get_current_user_id)):
    """Full pipeline: dubbed video, dub audio track and subtitles."""
    return _start(request, user_id, background, "localization", run_localization)


@router.post("/localize-audio")
def start_audio_localization(request: LocalizationRequest, background: BackgroundTasks,
                             user_id: str = Depends(get_current_user_id)):
    """Audio-only pipeline: a dubbed .aac track, no video encode."""
    return _start(request, user_id, background, "audio_dub", run_audio_localization)


def display_names(user_id: str, input_files: list) -> dict:
    """Readable names for dubs made from a Short: '<short title> (Short)'."""
    short_keys = [k for k in input_files if k and k.startswith("shorts/")]
    titles = db_service.short_titles(user_id, short_keys) if short_keys else {}
    return {key: f"{title} (Short)" for key, title in titles.items()}


def project_title(row: dict, names: dict):
    """The user's own name first, then a Short's title; None means 'show the file name'."""
    return row.get("display_name") or names.get(row.get("input_file"))


@router.get("/job/{job_id}")
def get_job_status(job_id: str, user_id: str = Depends(get_current_user_id)):
    row = get_owned_job(job_id, user_id)
    response = job_service.job_response(row)
    response["title"] = project_title(row, display_names(user_id, [row.get("input_file")]))
    if "results" in response:
        response["results"]["whatsapp_status"] = tasks.whatsapp_status(job_id)
    return response


@router.post("/{job_id}/approve")
def approve_script(job_id: str, request: ApproveRequest, background: BackgroundTasks,
                   user_id: str = Depends(get_current_user_id)):
    """The creator has checked the script: apply their edits and voice it."""
    row = get_owned_job(job_id, user_id)
    if row.get("status") != "review":
        raise HTTPException(status_code=400, detail="This script is not waiting for review.")
    segments = loads_json(row.get("draft_segments"), [])
    for line in request.lines:
        if line.index < len(segments):
            segments[line.index]["translated_text"] = " ".join(line.translated_text.split())
    if not any((s.get("translated_text") or "").strip() for s in segments):
        raise HTTPException(status_code=400, detail="The script is empty. Keep at least one line.")
    db_service.approve_script(job_id, segments)
    background.add_task(run_after_review, job_id, user_id)
    return {"job_id": job_id, "status": "pending"}


@router.post("/{job_id}/reanalyze")
def reanalyze(job_id: str, request: ReanalyzeRequest, background: BackgroundTasks,
              user_id: str = Depends(get_current_user_id)):
    """
    The creator says the video is in another language than Gemini heard:
    listen again with that language. Pauses again only if they asked to
    review the script.
    """
    row = get_owned_job(job_id, user_id)
    if row.get("status") != "review":
        raise HTTPException(status_code=400, detail="This dub is not waiting for you.")
    report = loads_json(row.get("cultural_report"), {})
    review = bool(report.get("review_requested"))
    language = row.get("target_language") or "hindi"
    runner = run_audio_localization if row.get("job_type") == "audio_dub" else run_localization
    job_service.update(job_id, JobStatus.PENDING, 5, f"Listening again in {request.source_language.title()}...")
    background.add_task(runner, job_id, user_id, row["input_file"], language, review, request.source_language)
    return {"job_id": job_id, "status": "pending"}


@router.post("/{job_id}/retry")
def retry_job(job_id: str, background: BackgroundTasks, user_id: str = Depends(get_current_user_id)):
    """
    Start a failed dub again from the same upload: no new upload needed. The
    new job keeps the project's name; the failed one is removed (its upload
    stays, it is the new job's input).
    """
    row = get_owned_job(job_id, user_id)
    if row.get("status") != "failed":
        raise HTTPException(status_code=400, detail="Only a failed dub can be tried again.")
    job_type = row.get("job_type") or "localization"
    runners = {"localization": run_localization, "audio_dub": run_audio_localization}
    if job_type not in runners:
        raise HTTPException(status_code=400, detail="This job cannot be tried again.")
    language = row.get("target_language") or "hindi"
    new_id = job_service.create_job(user_id, row["input_file"], language, job_type)
    if row.get("display_name"):
        db_service.rename_job(user_id, new_id, row["display_name"])
    db_service.delete_job(user_id, job_id)
    background.add_task(runners[job_type], new_id, user_id, row["input_file"], language)
    return {"job_id": new_id, "status": "pending"}


@router.post("/{job_id}/whatsapp")
def make_whatsapp_copy(job_id: str, background: BackgroundTasks, user_id: str = Depends(get_current_user_id)):
    """Start a 360p copy under WhatsApp's 16 MB limit. Poll the job for whatsapp_url."""
    row = get_owned_job(job_id, user_id)
    if row.get("status") != "complete" or row.get("job_type") == "audio_dub" or not row.get("output_s3_key"):
        raise HTTPException(status_code=400, detail="Only a finished video dub can have a WhatsApp copy.")
    if row.get("whatsapp_url"):
        return {"status": "ready", "whatsapp_url": s3_service.download_url(row["whatsapp_url"])}
    if not tasks.needs_whatsapp_copy(row.get("file_size_mb")):
        raise HTTPException(status_code=400, detail="This video is already small enough to send on WhatsApp.")
    if tasks.claim_whatsapp_copy(job_id):
        background.add_task(tasks.run_whatsapp_copy, job_id, row["output_s3_key"], row.get("target_language") or "dub")
    return {"status": "processing"}


@router.get("/job/{job_id}/analysis")
def get_job_analysis(job_id: str, user_id: str = Depends(get_current_user_id)):
    """Translated segments (for SRT) and the cultural analysis (for the insights view)."""
    row = get_owned_job(job_id, user_id)
    results = job_service.results(row)
    return {
        "segments": results["segments"],
        "cultural_analysis": results["cultural_analysis"],
        "cultural_report": results["cultural_report"],
    }


@router.post("/metadata")
async def generate_video_metadata(request: MetadataRequest, user_id: str = Depends(get_current_user_id)):
    """YouTube title, description and tags from the dubbed transcript."""
    row = get_owned_job(request.job_id, user_id)
    segments = job_service.results(row)["segments"]
    transcript = " ".join(s.get("translated_text", "") for s in segments).strip()
    if not transcript:
        raise HTTPException(status_code=400, detail="Transcript not available. Wait for the job to complete.")
    metadata = await run_in_threadpool(gemini_service.generate_metadata, transcript, row.get("target_language") or "hindi")
    if "error" in metadata:
        raise HTTPException(status_code=502, detail=metadata["error"])
    return metadata


@router.get("/languages")
def get_supported_languages():
    return {"languages": [{"code": code, "name": l["name"], "native": l["native"]} for code, l in LANGUAGES.items()]}


@router.get("/history")
def get_user_history(limit: int = 50, user_id: str = Depends(get_current_user_id)):
    """The user's jobs with fresh download URLs, plus dashboard stats."""
    rows = db_service.get_user_history(user_id, limit=min(max(limit, 1), 200))
    names = display_names(user_id, [r.get("input_file") for r in rows])
    videos = []
    for row in rows:
        results = job_service.results(row) if row.get("status") == "complete" else {}
        videos.append({
            "job_id": row["job_id"],
            "job_type": row.get("job_type") or "localization",
            "target_language": row.get("target_language"),
            "input_file": row.get("input_file") or "",
            "title": project_title(row, names),
            "status": row.get("status"),
            "message": row.get("message"),
            "error_message": row.get("error_message"),
            "created_at": row.get("created_at"),
            "input_url": s3_service.download_url(row.get("input_file")),
            "output_url": results.get("output_url"),
            "dub_audio_url": results.get("dub_audio_url"),
            "subtitle_url": results.get("subtitle_url"),
            "whatsapp_url": results.get("whatsapp_url"),
            "file_size_mb": results.get("file_size_mb"),
            "segments_count": row.get("segments_count"),
            "words_localized": row.get("words_localized"),
            "cultural_report": results.get("cultural_report"),
        })
    stats = {
        "total_projects": len(videos),
        "languages_used": len({v["target_language"] for v in videos if v["target_language"]}),
        "words_localized": sum(v["words_localized"] or 0 for v in videos if v["status"] == "complete"),
    }
    return {"success": True, "videos": videos, "count": len(videos), "stats": stats}


@router.patch("/{job_id}")
def rename_project(job_id: str, request: RenameRequest, user_id: str = Depends(get_current_user_id)):
    """Rename a project. Only the shown name changes; files and links stay the same."""
    get_owned_job(job_id, user_id)
    name = " ".join(request.name.split())[:MAX_NAME_LENGTH] or None
    db_service.rename_job(user_id, job_id, name)
    row = db_service.get_job(job_id) or {}
    return {"job_id": job_id, "title": project_title(row, display_names(user_id, [row.get("input_file")]))}


@router.delete("/{job_id}")
def delete_video(job_id: str, user_id: str = Depends(get_current_user_id)):
    """Delete a job, its output files and any Shorts cut from it."""
    row = db_service.delete_job(user_id, job_id)
    if not row:
        raise HTTPException(status_code=404, detail="Video not found")
    shorts = db_service.delete_shorts_for_source(job_id, user_id)
    keys = [row.get(k) for k in ("output_s3_key", "whatsapp_url", "subtitle_s3_key", "dub_audio_s3_key")]
    keys += [s.get("s3_key") for s in shorts]
    input_key = row.get("input_file") or ""
    if input_key.startswith("uploads/"):  # never delete a Short used as input
        keys.append(input_key)
    s3_service.delete_files(set(k for k in keys if k))
    return {"success": True, "message": f"Video {job_id} deleted"}
