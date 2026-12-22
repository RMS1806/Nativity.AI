"""
Shared test fixtures.

External services are replaced with in-memory fakes:
  FakeDB       - Postgres (services.db_service)
  FakeStorage  - Cloudflare R2 (services.s3_service); "public URLs" are local
                 file paths, which FFmpeg reads just like an http URL
  fake Gemini  - per test, through monkeypatch
FFmpeg is real: media tests generate their own short clips with lavfi.
"""

import copy
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import pytest

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)

from config import settings  # noqa: E402

# Keep tests offline and deterministic, whatever is in a local .env.
# (Set before any service module is imported, since services read settings at import.)
for _name in ("GOOGLE_API_KEY", "DATABASE_URL", "R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID",
              "R2_SECRET_ACCESS_KEY", "R2_BUCKET_NAME", "R2_PUBLIC_URL"):
    setattr(settings, _name, "")
settings.CLERK_ISSUER_URL = "https://clerk.test"

HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
_skip_no_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe not installed")


def needs_ffmpeg(obj):
    """Mark a test (or, via pytestmark, a module) as using real FFmpeg."""
    return pytest.mark.media(_skip_no_ffmpeg(obj))


# ── Media helpers ────────────────────────────────────────────────────────────

def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


_TONE_CACHE = {}


def make_tone(path, seconds, freq=440):
    """A sine tone, used as a stand-in TTS clip. Cached: spawning ffmpeg is slow on Windows."""
    key = (round(float(seconds), 2), freq, os.path.splitext(path)[1])
    cached = _TONE_CACHE.get(key)
    if cached and os.path.exists(cached):
        shutil.copy(cached, path)
        return path
    ffmpeg("-f", "lavfi", "-i", f"sine=frequency={freq}:duration={seconds}", "-ar", "24000", "-ac", "1", path)
    cache_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".media_cache")
    os.makedirs(cache_dir, exist_ok=True)
    cached = os.path.join(cache_dir, f"tone_{key[0]}_{freq}{key[2]}")
    shutil.copy(path, cached)
    _TONE_CACHE[key] = cached
    return path


def decoded_duration(path):
    """Duration by decoding (exact even for raw .aac, where ffprobe only estimates)."""
    r = subprocess.run(["ffmpeg", "-i", path, "-f", "null", "-"], capture_output=True, text=True)
    stamps = [part.split("time=")[1].split()[0] for part in r.stderr.split("\r") if "time=" in part]
    h, m, s = stamps[-1].split(":") if stamps else ("0", "0", "0")
    return int(h) * 3600 + int(m) * 60 + float(s)


def make_video(path, seconds=12, keyint=250, with_audio=True):
    """Test-pattern video with a quiet background hum."""
    args = ["-f", "lavfi", "-i", f"testsrc=duration={seconds}:size=640x360:rate=25"]
    if with_audio:
        args += ["-f", "lavfi", "-i", f"sine=frequency=110:duration={seconds}", "-af", "volume=0.3",
                 "-c:a", "aac", "-shortest"]
    args += ["-c:v", "libx264", "-preset", "ultrafast", "-g", str(keyint), "-keyint_min", str(keyint),
             "-sc_threshold", "0", "-pix_fmt", "yuv420p", path]
    ffmpeg(*args)
    return path


def mean_volume(path, start, duration):
    """Mean volume in dB of [start, start+duration] (-91 means silence)."""
    r = subprocess.run(["ffmpeg", "-v", "info", "-ss", str(start), "-t", str(duration), "-i", path,
                        "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True)
    for line in r.stderr.splitlines():
        if "mean_volume" in line:
            return float(line.split("mean_volume:")[1].split()[0])
    return -91.0


# ── Fakes ────────────────────────────────────────────────────────────────────

def _dumps(value):
    return json.dumps(value) if value else None


def _now(offset_s=0):
    return (datetime.now(timezone.utc) + timedelta(seconds=offset_s)).isoformat().replace("+00:00", "Z")


class FakeDB:
    """In-memory stand-in for services.db_service.DBService."""

    def __init__(self):
        self.videos = {}
        self.shorts = {}
        self.touches = 0

    def is_configured(self):
        return True

    def create_job(self, job_id, user_id, input_file, target_language, job_type="localization", message="",
                   source_job_id=None):
        self.videos[job_id] = dict(
            job_id=job_id, user_id=user_id, input_file=input_file, target_language=target_language,
            job_type=job_type, status="pending", progress=0, message=message, error_message=None,
            output_url=None, output_s3_key=None, whatsapp_url=None, subtitle_s3_key=None,
            dub_audio_s3_key=None, file_size_mb=None, segments_count=None, words_localized=None,
            cultural_report=None, cultural_analysis=None, draft_segments=None, display_name=None,
            short_id=source_job_id, created_at=_now(), updated_at=_now(),
        )

    def update_progress(self, job_id, status, progress, message):
        row = self.videos[job_id]
        if status is not None:
            row["status"] = status
        if progress is not None:
            row["progress"] = progress
        if message is not None:
            row["message"] = message
        row["updated_at"] = _now()

    def touch(self, job_id):
        self.touches += 1
        self.videos[job_id]["updated_at"] = _now()

    def fail_job(self, job_id, message, error):
        self.videos[job_id].update(status="failed", message=message, error_message=error, updated_at=_now())

    def complete_job(self, job_id, *, output_s3_key, results, whatsapp_s3_key=None, subtitle_s3_key=None,
                     dub_audio_s3_key=None, file_size_mb=None):
        import json
        dumps = lambda v: json.dumps(v) if v else None  # noqa: E731
        self.videos[job_id].update(
            status="complete", progress=100, message="Processing complete! Your output is ready.",
            output_url=output_s3_key, output_s3_key=output_s3_key, whatsapp_url=whatsapp_s3_key,
            subtitle_s3_key=subtitle_s3_key, dub_audio_s3_key=dub_audio_s3_key, file_size_mb=file_size_mb,
            segments_count=results.get("segments_count"), words_localized=results.get("words_localized"),
            cultural_report=dumps(results.get("cultural_report")),
            cultural_analysis=dumps(results.get("cultural_analysis")),
            draft_segments=dumps(results.get("segments")), updated_at=_now(),
        )

    def get_job(self, job_id):
        row = self.videos.get(job_id)
        return copy.deepcopy(row) if row else None

    def get_user_history(self, user_id, limit=50):
        rows = [r for r in self.videos.values()
                if r["user_id"] == user_id and (r["job_type"] or "localization") in ("localization", "audio_dub")]
        return copy.deepcopy(sorted(rows, key=lambda r: r["created_at"], reverse=True)[:limit])

    def get_shorts_runs(self, user_id):
        rows = [r for r in self.videos.values()
                if r["user_id"] == user_id and r["job_type"] == "shorts" and r["status"] != "complete"]
        return copy.deepcopy(sorted(rows, key=lambda r: r["created_at"], reverse=True))

    def save_for_review(self, job_id, segments, cultural_report, cultural_analysis):
        self.videos[job_id].update(status="review", progress=45, message="The script is ready for you to check.",
                                   draft_segments=_dumps(segments), cultural_report=_dumps(cultural_report),
                                   cultural_analysis=_dumps(cultural_analysis), updated_at=_now())

    def approve_script(self, job_id, segments):
        self.videos[job_id].update(status="pending", progress=45, message="Generating the voice...",
                                   approved_segments=_dumps(segments), updated_at=_now())

    def set_whatsapp_key(self, job_id, key):
        self.videos[job_id]["whatsapp_url"] = key

    def rename_job(self, user_id, job_id, display_name):
        row = self.videos.get(job_id)
        if not row or row["user_id"] != user_id:
            return False
        row["display_name"] = display_name
        return True

    def delete_job(self, user_id, job_id):
        row = self.videos.get(job_id)
        if not row or row["user_id"] != user_id:
            return None
        return self.videos.pop(job_id)

    def create_short(self, short_id, source_job_id, user_id, title, start_time_s, end_time_s, s3_key, description=""):
        self.shorts[short_id] = dict(short_id=short_id, source_job_id=source_job_id, user_id=user_id, title=title,
                                     start_time_s=start_time_s, end_time_s=end_time_s, s3_key=s3_key,
                                     status="ready", description=description, created_at=_now())

    def get_shorts_for_source(self, source_job_id, user_id):
        return [dict(s) for s in self.shorts.values() if s["source_job_id"] == source_job_id and s["user_id"] == user_id]

    def get_user_shorts_sources(self, user_id):
        ids = {s["source_job_id"] for s in self.shorts.values() if s["user_id"] == user_id}
        return [{"source_job_id": i, "shorts_count": sum(1 for s in self.shorts.values() if s["source_job_id"] == i)}
                for i in ids]

    def short_titles(self, user_id, s3_keys):
        return {s["s3_key"]: s["title"] for s in self.shorts.values()
                if s["user_id"] == user_id and s["s3_key"] in s3_keys}

    def user_owns_short_key(self, s3_key, user_id):
        return any(s["s3_key"] == s3_key and s["user_id"] == user_id for s in self.shorts.values())

    def rename_short(self, short_id, user_id, title):
        short = self.shorts.get(short_id)
        if not short or short["user_id"] != user_id:
            return False
        short["title"] = title
        return True

    def delete_short(self, short_id, user_id):
        short = self.shorts.get(short_id)
        if not short or short["user_id"] != user_id:
            return None
        return self.shorts.pop(short_id)

    def delete_shorts_for_source(self, source_job_id, user_id):
        gone = [s for s in self.shorts.values() if s["source_job_id"] == source_job_id and s["user_id"] == user_id]
        for s in gone:
            self.shorts.pop(s["short_id"])
        return gone


class FakeStorage:
    """In-memory R2: keys map to local files; public URLs are those file paths."""

    def __init__(self, root):
        self.root = root
        self.objects = {}   # key -> local path
        self.deleted = []

    def is_configured(self):
        return True

    def put(self, key, source_path):
        dest = os.path.join(self.root, key.replace("/", "__"))
        shutil.copy(source_path, dest)
        self.objects[key] = dest
        return key

    def public_url(self, key):
        return self.objects.get(key)

    def download_url(self, key):
        return f"https://cdn.test/{key}" if key else None

    def generate_presigned_upload_url(self, user_id, file_name, content_type="video/mp4"):
        from services.s3_service import safe_filename
        key = f"uploads/{safe_filename(user_id)}/abc123/{safe_filename(file_name)}"
        return {"upload_url": f"https://r2.test/put/{key}", "file_key": key, "bucket": "test", "expires_in": 3600}

    def upload_file(self, local_path, key):
        self.put(key, local_path)
        return {"success": True, "key": key}

    def download_file(self, key, local_path):
        if key not in self.objects:
            return {"error": "not found"}
        shutil.copy(self.objects[key], local_path)
        return {"success": True, "local_path": local_path}

    def delete_files(self, keys):
        keys = [k for k in keys if k]
        for k in keys:
            self.objects.pop(k, None)
        self.deleted.extend(keys)
        return len(keys)

    def delete_file(self, key):
        return self.delete_files([key])


# ── Fixtures ─────────────────────────────────────────────────────────────────

@pytest.fixture
def fake_db(monkeypatch):
    db = FakeDB()
    import routes.shorts
    import routes.video
    import services.job_service
    import tasks
    monkeypatch.setattr(services.job_service.job_service, "db", db)
    for module in (routes.video, routes.shorts, tasks):
        monkeypatch.setattr(module, "db_service", db)
    return db


@pytest.fixture
def fake_storage(monkeypatch, tmp_path):
    root = tmp_path / "r2"
    root.mkdir()
    storage = FakeStorage(str(root))
    import routes.shorts
    import routes.video
    import services.job_service
    import tasks
    monkeypatch.setattr(services.job_service.job_service, "storage", storage)
    for module in (routes.video, routes.shorts, tasks):
        monkeypatch.setattr(module, "s3_service", storage)
    return storage


@pytest.fixture
def tts_tones(monkeypatch):
    """Replace edge-tts with local tones whose length grows with the text."""
    from services.tts_service import TTSService

    async def fake_synthesize(self, text, voice, file_path, rate=0, pitch="+0Hz"):
        seconds = max(0.5, min(len(text) * 0.08, 6.0)) / (1 + rate / 100)
        make_tone(file_path, round(seconds, 2))

    monkeypatch.setattr(TTSService, "synthesize", fake_synthesize)


@pytest.fixture
def no_sleep(monkeypatch):
    import services.gemini_service as gs
    monkeypatch.setattr(gs.time, "sleep", lambda s: None)
