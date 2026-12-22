"""
Processing pipelines. Routes start these with FastAPI BackgroundTasks; they
run in the API process, one at a time (Render's free tier has 512 MB RAM).

  run_localization      upload -> Gemini -> TTS -> FFmpeg dubbed video -> R2
  run_audio_localization upload -> Gemini (audio) -> TTS -> dubbed audio track -> R2
  run_shorts_generation  finished video -> Gemini clip picks -> cut clips -> R2
  run_whatsapp_copy      finished video -> 360p copy under 16 MB -> R2 (on request)
"""

import asyncio
import glob
import math
import os
import shutil
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from typing import Callable, Optional

from config import LANGUAGES
from models import JobStatus
from services.db_service import db_service
from services.ffmpeg_service import ffmpeg_service, format_timestamp, parse_timestamp
from services.gemini_service import gemini_service
from services.job_service import job_service, loads_json
from services.s3_service import s3_service
from services.tts_service import MAX_RATE_PERCENT, TTSService, resolve_gender

CHUNK_THRESHOLD_S = 150.0     # longer videos are analyzed in chunks...
CHUNK_TARGET_S = 120.0        # ...of about this length, cut at silences: Gemini skips more in long answers
ANALYSIS_ATTEMPTS = 3         # an incomplete answer is asked for again, up to this many tries in all
MIN_COVERAGE = 0.4            # lines must cover at least this share of the media...
MIN_REACH = 0.75              # ...and reach at least this far into it
WHATSAPP_LIMIT_MB = 15
SHORTEN_ABOVE = 1.15
SOURCE_CONFIDENCE_MIN = 0.6   # below this, ask the creator which language the video is in          # a line needing more than this speed-up is rewritten shorter first
STALE_TEMP_DIR_S = 2 * 3600

# One pipeline at a time: concurrent FFmpeg encodes would OOM the instance.
_pipeline_lock = threading.Semaphore(1)

# WhatsApp copies being made or that failed, by job id. In memory: the API
# runs as one process, and after a restart the creator can just ask again.
_whatsapp_state: dict = {}


class PipelineError(Exception):
    """A pipeline step failed; the message is shown to the user."""


# ── Shared helpers ───────────────────────────────────────────────────────────

def _cleanup_stale_temp_dirs(max_age_s: int = STALE_TEMP_DIR_S) -> None:
    """Remove temp dirs left behind by a crashed job."""
    cutoff = time.time() - max_age_s
    for path in glob.glob(os.path.join(tempfile.gettempdir(), "nativity_*")):
        try:
            if os.path.isdir(path) and os.path.getmtime(path) < cutoff:
                shutil.rmtree(path, ignore_errors=True)
        except OSError:
            pass


@contextmanager
def _workspace(prefix: str):
    path = tempfile.mkdtemp(prefix=prefix)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def _run_job(job_id: str, body: Callable[[], None]) -> None:
    """Heartbeat + one-at-a-time lock + failure recording around a pipeline body."""
    _cleanup_stale_temp_dirs()
    with job_service.heartbeat(job_id):
        if not _pipeline_lock.acquire(blocking=False):
            job_service.update(job_id, message="Waiting for the previous video to finish...")
            _pipeline_lock.acquire()
        try:
            body()
        except Exception as err:
            print(f"[Job {job_id[:8]}] failed: {err}")
            job_service.fail_job(job_id, str(err))
        finally:
            _pipeline_lock.release()


def _download(file_key: str, local_path: str) -> str:
    """
    The upload on local disk. Every step reads this copy, not the R2 URL:
    a fragmented MP4 (screen recorders, browser recordings, some editors)
    spreads its index through the whole file, so reading it over HTTP means
    hundreds of small requests, minutes even to read its duration.

    A fragmented upload is also rewritten as a normal MP4 (same streams, no
    re-encode) and stored back under its key, so browsers can play the
    original straight away too.
    """
    dl = s3_service.download_file(file_key, local_path)
    if "error" in dl:
        raise PipelineError(f"Download failed: {dl['error']}")
    if ffmpeg_service.is_fragmented_mp4(local_path):
        fixed = local_path + ".faststart.mp4"
        if ffmpeg_service.remux_faststart(local_path, fixed):
            os.replace(fixed, local_path)
            up = s3_service.upload_file(local_path, file_key)
            print(f"[Storage] fragmented upload rewritten as a normal MP4: {file_key}"
                  + (f" (could not store it back: {up['error']})" if "error" in up else ""))
    return local_path


def _require_public_url(file_key: str) -> str:
    url = s3_service.public_url(file_key)
    if not url:
        raise PipelineError("R2_PUBLIC_URL is not configured on the server.")
    return url


def _check_analysis(result: dict) -> dict:
    if "error" in result:
        raise PipelineError(f"Gemini analysis failed: {result['error']}")
    if not result.get("segments"):
        raise PipelineError("No speech was found in this video.")
    # Gemini answers in decimal seconds; store one format everywhere: 'MM:SS.ss'.
    for seg in result["segments"]:
        seg["start_time"] = format_timestamp(parse_timestamp(seg.get("start_time", 0)))
        seg["end_time"] = format_timestamp(parse_timestamp(seg.get("end_time", 0)))
    return result


def _synthesize(job_id: str, analysis: dict, language: str, temp_dir: str) -> list:
    job_service.update(job_id, JobStatus.GENERATING_AUDIO, 50, "Generating localized voice audio...")
    tts = TTSService(output_dir=os.path.join(temp_dir, "tts"))
    clips = asyncio.run(tts.generate_segments(
        analysis["segments"], language, resolve_gender(analysis.get("tts_instructions")),
    ))
    if not clips:
        raise PipelineError("Voice generation failed for every line.")
    _fit_clips(job_id, tts, clips, analysis["segments"], language)
    job_service.update(job_id, progress=70, message=f"Generated {len(clips)} voice clips")
    return _clip_dicts(clips)


def _clip_dicts(clips) -> list:
    return [{"file_path": c.file_path, "start_time": c.start_time, "end_time": c.end_time} for c in clips]


def _fit_clips(job_id: str, tts: TTSService, clips: list, segments: list, language: str) -> None:
    """
    Make long lines fit their time without sounding rushed, in order of how
    natural the result sounds:
      1. a line may run into the pause after it (plan_segments' room);
      2. a line that would still need more than SHORTEN_ABOVE is rewritten
         shorter by Gemini (one request for all of them) and voiced again;
         its script and subtitles follow the new wording;
      3. what is left is voiced again up to MAX_RATE_PERCENT faster by the
         voice itself;
      4. only then does FFmpeg speed the audio up (stitch time, capped at 2x).
    Any step that fails keeps the lines as they were.
    """
    def plan() -> dict:
        by_path = {p.file_path: p for p in ffmpeg_service.plan_segments(_clip_dicts(clips))}
        return {c.index: by_path[c.file_path] for c in clips if c.file_path in by_path}

    planned = plan()
    tightened = 0
    too_long = [c for c in clips if c.index in planned and planned[c.index].needed_tempo > SHORTEN_ABOVE]
    if too_long:
        job_service.update(job_id, message=f"Tightening {len(too_long)} long lines...")
        shorter = gemini_service.shorten_lines(
            [{"id": c.index, "text": c.text, "seconds_now": planned[c.index].audio_s,
              "seconds_max": planned[c.index].fit_s} for c in too_long],
            language,
        )
        print(f"[Job {job_id[:8]}] asked Gemini to shorten {len(too_long)} lines, got "
              f"{0 if 'error' in shorter else len(shorter)} back")
        if "error" in shorter:
            print(f"[Job {job_id[:8]}] could not shorten lines, keeping them: {shorter['error']}")
        elif shorter:
            for clip in asyncio.run(tts.revoice(clips, shorter, {})):
                segments[clip.index]["translated_text"] = clip.text
                tightened += 1
            planned = plan()

    rates = {}
    for clip in clips:
        line = planned.get(clip.index)
        if line and line.needed_tempo > 1.0:
            rates[clip.index] = min(MAX_RATE_PERCENT, 5 * math.ceil((line.needed_tempo - 1) * 100 / 5))
    if rates:
        asyncio.run(tts.revoice(clips, {}, rates))
    print(f"[Job {job_id[:8]}] fitting: {len(too_long)} lines too long, {tightened} rewritten shorter, "
          f"{len(rates)} voiced faster")


def _words(segments: list) -> int:
    return sum(len((s.get("translated_text") or "").split()) for s in segments)


def build_vtt(segments: list) -> str:
    """WebVTT subtitles from translated segments."""
    def fmt(seconds: float) -> str:
        h, rem = divmod(max(seconds, 0.0), 3600)
        m, s = divmod(rem, 60)
        return f"{int(h):02d}:{int(m):02d}:{s:06.3f}"

    lines = ["WEBVTT", ""]
    cue = 0
    for seg in segments:
        text = (seg.get("translated_text") or "").strip()
        if not text:
            continue
        cue += 1
        start = parse_timestamp(seg.get("start_time", 0))
        end = parse_timestamp(seg.get("end_time", 0))
        lines += [str(cue), f"{fmt(start)} --> {fmt(max(end, start))}", text, ""]
    return "\n".join(lines)


# ── Gemini analysis strategies ───────────────────────────────────────────────

def _coverage(result: dict, duration: float) -> tuple:
    """(share of the media covered by lines, how far the last line reaches, lines starting past the end)."""
    times = [(parse_timestamp(s.get("start_time", 0)), parse_timestamp(s.get("end_time", 0)))
             for s in result.get("segments") or []]
    covered = sum(max(0.0, min(end, duration) - max(start, 0.0)) for start, end in times)
    reach = max((min(end, duration) for _, end in times), default=0.0)
    late = sum(1 for start, _ in times if start >= duration + 1.0)
    return covered / duration, reach / duration, late


def _complete_analysis(ask: Callable[[], dict], duration: float, label: str) -> dict:
    """
    Gemini sometimes answers with only the first few lines, or lumps minutes
    into a handful, or times lines past the end. Check each answer, ask again
    when it looks incomplete (up to ANALYSIS_ATTEMPTS tries), and keep the
    most complete one. Lines that start after the end are dropped. A video
    with little speech just ends up with its best answer.
    """
    best, best_score = None, float("-inf")
    for attempt in range(ANALYSIS_ATTEMPTS):
        result = ask()
        if "error" in result:
            if best is not None:
                break
            return result
        coverage, reach, late = _coverage(result, duration) if duration > 0 else (1.0, 1.0, 0)
        score = coverage - 0.1 * late
        if score > best_score:
            best, best_score = result, score
        if coverage >= MIN_COVERAGE and reach >= MIN_REACH and late == 0:
            break
        print(f"[Analysis] {label}: incomplete answer ({len(result.get('segments') or [])} lines cover "
              f"{coverage:.0%}, reach {reach:.0%}, {late} past the end)"
              + (", asking again" if attempt < ANALYSIS_ATTEMPTS - 1 else ", keeping the best answer"))
    if duration > 0:
        best["segments"] = [s for s in best.get("segments") or []
                            if parse_timestamp(s.get("start_time", 0)) < duration + 0.5]
    return best


def analyze_in_chunks(video_path: str, language: str, temp_dir: str, video_url: Optional[str] = None,
                      source_language: Optional[str] = None) -> dict:
    """
    Long videos: split at silences into ~4 min chunks, analyze each chunk
    (with the previous chunk's last lines as context), then shift timestamps
    back to the full video's timeline and merge. video_path is the local copy.
    """
    audio = os.path.join(temp_dir, "vad.m4a")
    if not ffmpeg_service.extract_audio(video_path, audio, for_analysis=True):
        raise PipelineError("Could not read the video's audio track.")
    chunks = ffmpeg_service.find_silence_cut_points(audio, target_s=CHUNK_TARGET_S)
    os.remove(audio)
    if len(chunks) <= 1:
        total = chunks[0][1] if chunks else 0.0
        if video_url:
            return _complete_analysis(lambda: gemini_service.analyze_video(
                video_url=video_url, target_language=language, source_language=source_language), total, "video")
        return _complete_analysis(lambda: gemini_service.analyze_video(
            video_path=video_path, target_language=language, source_language=source_language), total, "video")

    merged: Optional[dict] = None
    segments, cultural = [], []
    context = None
    for i, (start, end) in enumerate(chunks):
        path = os.path.join(temp_dir, f"chunk_{i:03d}.mp4")
        if not ffmpeg_service.cut_analysis_chunk(video_path, start, end - start, path):
            raise PipelineError(f"Could not cut part {i + 1} of the video.")
        # After the first part, every part is told the language the first one heard.
        hint = source_language or (merged or {}).get("source_language")
        hint = hint if hint and hint != "unknown" else None
        result = _complete_analysis(
            lambda: gemini_service.analyze_video(video_path=path, target_language=language,
                                                 continuation_context=context, source_language=hint),
            end - start, f"part {i + 1}/{len(chunks)}")
        os.remove(path)
        if "error" in result:
            raise PipelineError(f"Gemini analysis failed on part {i + 1}/{len(chunks)}: {result['error']}")
        for seg in result.get("segments", []):
            seg["start_time"] = format_timestamp(parse_timestamp(seg.get("start_time", 0)) + start)
            seg["end_time"] = format_timestamp(parse_timestamp(seg.get("end_time", 0)) + start)
            segments.append(seg)
        for item in result.get("cultural_analysis", []):
            if "timestamp" in item:
                item["timestamp"] = format_timestamp(parse_timestamp(item["timestamp"]) + start)
            cultural.append(item)
        tail = result.get("segments", [])[-2:]
        context = " ".join(s.get("original_text", "") for s in tail) or None
        merged = merged or result

    merged["segments"] = segments
    merged["cultural_analysis"] = cultural
    return merged


def analyze_video_source(job_id: str, video_url: str, language: str,
                         local_path: str, temp_dir: str, source_language: Optional[str] = None) -> dict:
    """Pick the cheapest analysis route that works for this video (already downloaded to local_path)."""
    info = ffmpeg_service.probe(local_path)
    if "error" in info:
        raise PipelineError(f"Could not read the uploaded video: {info['error']}")
    duration, codec = info["duration"], info["video_codec"]
    print(f"[Job {job_id[:8]}] duration={duration:.1f}s codec={codec}")

    if duration > CHUNK_THRESHOLD_S:
        return analyze_in_chunks(local_path, language, temp_dir, video_url=video_url,
                                 source_language=source_language)

    def from_disk() -> dict:
        return gemini_service.analyze_video(video_path=local_path, target_language=language,
                                            source_language=source_language)

    def ask() -> dict:
        # Gemini's URL fetcher reliably handles only H.264; other codecs go
        # through the Files API, which transcodes on Google's side.
        if codec and codec != "h264":
            return from_disk()
        result = gemini_service.analyze_video(video_url=video_url, target_language=language,
                                              source_language=source_language)
        if "error" in result and ("400" in result["error"] or "invalid_argument" in result["error"].lower()):
            print(f"[Job {job_id[:8]}] URL fetch rejected, falling back to upload: {result['error']}")
            return from_disk()
        return result

    return _complete_analysis(ask, duration, "video")


# ── Pipelines ────────────────────────────────────────────────────────────────

def run_localization(job_id: str, user_id: str, file_key: str, target_language: str, review: bool = False,
                     source_language: Optional[str] = None) -> None:
    _run_job(job_id, lambda: _localize(job_id, file_key, target_language, review, source_language))


def run_audio_localization(job_id: str, user_id: str, file_key: str, target_language: str,
                           review: bool = False, source_language: Optional[str] = None) -> None:
    _run_job(job_id, lambda: _localize_audio(job_id, file_key, target_language, review, source_language))


def _check_source(job_id: str, analysis: dict, language: str, review: bool, source_language: Optional[str]) -> bool:
    """
    Record what was heard, refuse a video already in the target language, and
    say whether to pause for the creator: they asked to review, or Gemini was
    unsure of the language (and the creator did not name it).
    """
    heard = analysis.get("source_language") or "unknown"
    confidence = float(analysis.get("source_language_confidence") or 0.0)
    unsure = not source_language and confidence < SOURCE_CONFIDENCE_MIN
    if heard == language and not unsure:
        raise PipelineError(f"This video is already in {LANGUAGES[language]['name']}. Choose another language to dub it into.")
    report = analysis.get("cultural_report")
    report = report if isinstance(report, dict) else {}
    report.update(source_language=heard, source_confidence=round(confidence, 2),
                  source_unsure=unsure, review_requested=review)
    analysis["cultural_report"] = report
    print(f"[Job {job_id[:8]}] heard {heard} ({confidence:.2f}){', asking the creator' if unsure else ''}")
    return review or unsure


def run_after_review(job_id: str, user_id: str) -> None:
    """Second half of a job the creator paused to check: voice the approved script and mix."""
    _run_job(job_id, lambda: _continue_after_review(job_id))


def _pause_for_review(job_id: str, analysis: dict) -> None:
    """
    Stop after translation and keep the draft for the creator. The video-wide
    voice gender is written onto lines that have none, so the second half
    needs nothing but the script.
    """
    default = resolve_gender(analysis.get("tts_instructions"))
    for seg in analysis["segments"]:
        if not seg.get("speaker_gender"):
            seg["speaker_gender"] = default
    db_service.save_for_review(job_id, analysis["segments"], analysis.get("cultural_report"),
                               analysis.get("cultural_analysis"))
    print(f"[Job {job_id[:8]}] waiting for the creator to check the script")


def _continue_after_review(job_id: str) -> None:
    row = db_service.get_job(job_id)
    if not row:
        raise PipelineError("This job no longer exists.")
    segments = loads_json(row.get("approved_segments"), None) or loads_json(row.get("draft_segments"), [])
    analysis = {
        "segments": segments,
        "cultural_report": loads_json(row.get("cultural_report"), {}),
        "cultural_analysis": loads_json(row.get("cultural_analysis"), []),
    }
    language = row.get("target_language") or "hindi"
    if row.get("job_type") == "audio_dub":
        with _workspace(f"nativity_audio_{job_id[:8]}_") as tmp:
            _finish_audio(job_id, row["input_file"], language, analysis, tmp)
    else:
        with _workspace(f"nativity_{job_id[:8]}_") as tmp:
            _finish_video(job_id, row["input_file"], language, analysis, tmp)


def _localize(job_id: str, file_key: str, language: str, review: bool = False,
              source_language: Optional[str] = None) -> None:
    video_url = _require_public_url(file_key)
    with _workspace(f"nativity_{job_id[:8]}_") as tmp:
        local_video = os.path.join(tmp, "input.mp4")
        job_service.update(job_id, JobStatus.ANALYZING, 10, "Getting your video ready...")
        _download(file_key, local_video)
        job_service.update(job_id, progress=15, message="Gemini is analyzing your video...")
        analysis = _check_analysis(analyze_video_source(job_id, video_url, language, local_video, tmp,
                                                        source_language))
        if _check_source(job_id, analysis, language, review, source_language):
            _pause_for_review(job_id, analysis)
            return
        job_service.update(job_id, progress=45, message=f"Analysis complete! Found {len(analysis['segments'])} segments")
        _finish_video(job_id, file_key, language, analysis, tmp)


def _finish_video(job_id: str, file_key: str, language: str, analysis: dict, tmp: str) -> None:
    """Voice the script, mix it into the video, upload the results and complete the job."""
    segments = analysis["segments"]
    local_video = os.path.join(tmp, "input.mp4")
    output_video = os.path.join(tmp, "localized.mp4")

    clips = _synthesize(job_id, analysis, language, tmp)
    if not os.path.exists(local_video):
        _download(file_key, local_video)

    job_service.update(job_id, JobStatus.STITCHING, 75, "Mixing the dubbed audio into your video...")
    stitched = ffmpeg_service.stitch_video(local_video, clips, output_video)
    if not stitched.success:
        raise PipelineError(f"Video stitching failed: {stitched.error}")
    os.remove(local_video)
    shutil.rmtree(os.path.join(tmp, "tts"), ignore_errors=True)

    job_service.update(job_id, progress=85, message="Uploading your localized video...")
    prefix = f"outputs/{job_id}"

    # Audio-only track, for YouTube's multi-language audio feature.
    dub_key = None
    dub_path = os.path.join(tmp, "dub_audio.aac")
    if ffmpeg_service.extract_track(output_video, dub_path):
        dub_key = f"{prefix}/dub_audio_{language}.aac"
        if "error" in s3_service.upload_file(dub_path, dub_key):
            dub_key = None

    output_key = f"{prefix}/localized_{language}.mp4"
    up = s3_service.upload_file(output_video, output_key)
    if "error" in up:
        raise PipelineError(f"Upload failed: {up['error']}")

    subtitle_key = f"{prefix}/subtitles_{language}.vtt"
    vtt_path = os.path.join(tmp, "subtitles.vtt")
    with open(vtt_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(build_vtt(segments))
    if "error" in s3_service.upload_file(vtt_path, subtitle_key):
        subtitle_key = None

    job_service.complete_job(
        job_id,
        output_s3_key=output_key,
        subtitle_s3_key=subtitle_key,
        dub_audio_s3_key=dub_key,
        file_size_mb=stitched.file_size_mb,
        results={
            "segments": segments,
            "segments_count": len(segments),
            "words_localized": _words(segments),
            "cultural_report": analysis.get("cultural_report"),
            "cultural_analysis": analysis.get("cultural_analysis"),
        },
    )
    print(f"[Job {job_id[:8]}] complete")


def _localize_audio(job_id: str, file_key: str, language: str, review: bool = False,
                    source_language: Optional[str] = None) -> None:
    with _workspace(f"nativity_audio_{job_id[:8]}_") as tmp:
        analysis_audio = os.path.join(tmp, "analysis.m4a")
        job_service.update(job_id, JobStatus.ANALYZING, 10, "Extracting audio track...")
        source = _download(file_key, os.path.join(tmp, "input.mp4"))
        if not ffmpeg_service.extract_audio(source, analysis_audio, for_analysis=True):
            raise PipelineError("Could not read the video's audio track.")

        job_service.update(job_id, progress=25, message="Gemini is analyzing the audio...")
        audio_length = ffmpeg_service.duration(analysis_audio)
        analysis = _check_analysis(_complete_analysis(
            lambda: gemini_service.analyze_audio(analysis_audio, target_language=language,
                                                 source_language=source_language),
            audio_length, "audio"))
        if _check_source(job_id, analysis, language, review, source_language):
            _pause_for_review(job_id, analysis)
            return
        job_service.update(job_id, progress=45, message=f"Analysis done! {len(analysis['segments'])} segments found")
        _finish_audio(job_id, file_key, language, analysis, tmp)


def _finish_audio(job_id: str, file_key: str, language: str, analysis: dict, tmp: str) -> None:
    """Voice the script, mix it over the original audio, upload and complete the job."""
    segments = analysis["segments"]
    source = os.path.join(tmp, "input.mp4")
    original_audio = os.path.join(tmp, "original.m4a")
    output_path = os.path.join(tmp, "dubbed.aac")

    if not os.path.exists(source):
        _download(file_key, source)
    if not ffmpeg_service.extract_audio(source, original_audio):
        raise PipelineError("Could not extract the original audio.")
    os.remove(source)

    clips = _synthesize(job_id, analysis, language, tmp)

    job_service.update(job_id, JobStatus.STITCHING, 75, "Mixing dubbed audio track...")
    mixed = ffmpeg_service.mix_audio_dub(original_audio, clips, output_path)
    if not mixed.success:
        raise PipelineError(f"Audio mix failed: {mixed.error}")

    job_service.update(job_id, progress=90, message="Uploading dubbed audio...")
    output_key = f"outputs/{job_id}/dubbed_audio_{language}.aac"
    up = s3_service.upload_file(output_path, output_key)
    if "error" in up:
        raise PipelineError(f"Upload failed: {up['error']}")

    job_service.complete_job(
        job_id,
        output_s3_key=output_key,
        dub_audio_s3_key=output_key,
        file_size_mb=mixed.file_size_mb,
        results={
            "segments": segments,
            "segments_count": len(segments),
            "words_localized": _words(segments),
            "cultural_report": analysis.get("cultural_report"),
            "cultural_analysis": analysis.get("cultural_analysis"),
        },
    )
    print(f"[Job {job_id[:8]}] audio dub complete")


def run_shorts_generation(run_id: str, source_job_id: str, user_id: str, video_key: str,
                          target_count: int = 5) -> None:
    """Cut Shorts from a stored video, tracked as a 'shorts' job (run_id) like any other job."""
    _run_job(run_id, lambda: _cut_shorts(run_id, source_job_id, user_id, video_key, target_count))


def _cut_shorts(run_id: str, source_job_id: str, user_id: str, video_key: str, target_count: int) -> None:
    created = generate_shorts(source_job_id, user_id, video_key, target_count, run_id=run_id)
    if created == 0:
        raise PipelineError("No clear standalone moments were found in this video.")
    job_service.complete_job(run_id, output_s3_key=None, results={"segments_count": created})
    print(f"[Shorts {source_job_id[:8]}] created {created} clip(s)")


def generate_shorts(source_job_id: str, user_id: str, video_key: str, target_count: int,
                    run_id: Optional[str] = None) -> int:
    """
    Gemini watches a light copy of the video (360p, 1 frame a second, a few MB
    even for a long video; the full-quality dub can be far over what Gemini
    accepts) and picks the moments; the clips are cut from the full-quality file.
    """
    def progress(pct: int, message: str) -> None:
        if run_id:
            job_service.update(run_id, JobStatus.ANALYZING if pct < 70 else JobStatus.STITCHING, pct, message)

    created = 0
    with _workspace(f"nativity_shorts_{source_job_id[:8]}_") as tmp:
        progress(10, "Getting the video ready...")
        source = _download(video_key, os.path.join(tmp, "source.mp4"))
        info = ffmpeg_service.probe(source)
        duration = 0.0 if "error" in info else info["duration"]
        light = os.path.join(tmp, "light.mp4")
        if not ffmpeg_service.cut_analysis_chunk(source, 0.0, duration or 36000.0, light):
            raise PipelineError("Could not read the video.")

        progress(30, "Finding the best moments...")
        suggestion = gemini_service.generate_shorts_suggestions(light, target_count, duration)
        os.remove(light)
        if "error" in suggestion:
            raise PipelineError(suggestion["error"])

        clips = suggestion["clips"]
        for i, clip in enumerate(clips):
            progress(70 + int(25 * i / max(len(clips), 1)), f"Cutting Short {i + 1} of {len(clips)}...")
            try:
                start = float(clip.get("start_time_s", 0))
                end = float(clip.get("end_time_s", 0))
            except (TypeError, ValueError):
                continue
            if duration > 0:
                end = min(end, duration)
            if start < 0 or end <= start or (duration > 0 and start >= duration):
                continue

            short_id = str(uuid.uuid4())
            path = os.path.join(tmp, f"short_{i:03d}.mp4")
            if not ffmpeg_service.extract_clip(source, start, end, path):
                continue
            key = f"shorts/{source_job_id}/{short_id}.mp4"
            if "error" in s3_service.upload_file(path, key):
                continue
            os.remove(path)
            db_service.create_short(short_id, source_job_id, user_id, clip.get("title") or f"Clip {i + 1}",
                                    start, end, key, clip.get("description") or "")
            created += 1
    return created


# ── WhatsApp copy, made only when the creator asks ───────────────────────────
# Re-encoding a whole video is the most expensive thing the server does, so it
# is not part of every dub.

def needs_whatsapp_copy(file_size_mb) -> bool:
    return file_size_mb is not None and float(file_size_mb) > WHATSAPP_LIMIT_MB


def whatsapp_status(job_id: str) -> Optional[str]:
    """'processing', 'failed' or None (not asked for, or finished)."""
    return _whatsapp_state.get(job_id)


def claim_whatsapp_copy(job_id: str) -> bool:
    """Mark a copy as being made. False if one is already on its way."""
    if _whatsapp_state.get(job_id) == "processing":
        return False
    _whatsapp_state[job_id] = "processing"
    return True


def run_whatsapp_copy(job_id: str, output_key: str, language: str) -> None:
    try:
        with _pipeline_lock, _workspace(f"nativity_wa_{job_id[:8]}_") as tmp:
            source = os.path.join(tmp, "localized.mp4")
            dl = s3_service.download_file(output_key, source)
            if "error" in dl:
                raise PipelineError(f"Download failed: {dl['error']}")
            path = os.path.join(tmp, "whatsapp.mp4")
            made = ffmpeg_service.create_whatsapp_version(source, path)
            if not made.success:
                raise PipelineError(f"Encoding failed: {made.error}")
            key = f"outputs/{job_id}/whatsapp_{language}.mp4"
            up = s3_service.upload_file(path, key)
            if "error" in up:
                raise PipelineError(f"Upload failed: {up['error']}")
            db_service.set_whatsapp_key(job_id, key)
        _whatsapp_state.pop(job_id, None)
        print(f"[Job {job_id[:8]}] WhatsApp copy ready")
    except Exception as err:
        print(f"[Job {job_id[:8]}] WhatsApp copy failed: {err}")
        _whatsapp_state[job_id] = "failed"
