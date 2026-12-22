"""TTS voice handling, R2 key/URL helpers, and the job lifecycle (heartbeat, stale jobs)."""

import asyncio
import time
from datetime import datetime, timedelta, timezone

import pytest

from config import LANGUAGES, settings
from conftest import FakeDB, FakeStorage
from services.job_service import JobService
from services.s3_service import S3Service, key_from_url, safe_filename
from services.tts_service import TTSService, get_voice, resolve_gender


# ── TTS ──────────────────────────────────────────────────────────────────────

def test_every_language_has_both_voices():
    for code, lang in LANGUAGES.items():
        assert set(lang["voices"]) == {"male", "female"}, code


def test_voice_selection_and_fallbacks():
    assert get_voice("tamil", "male") == "ta-IN-ValluvarNeural"
    assert get_voice("TAMIL", "female") == "ta-IN-PallaviNeural"
    assert get_voice("klingon", "male") == "hi-IN-MadhurNeural"
    assert get_voice("hindi", "robot") == "hi-IN-SwaraNeural"


def test_resolve_gender():
    assert resolve_gender({"recommended_voice_gender": "male"}) == "male"
    assert resolve_gender({"recommended_voice_gender": "mixed"}) == "female"
    assert resolve_gender(None) == "female"


def test_generate_segments_skips_empty_and_failed_lines(tmp_path, monkeypatch):
    calls = []

    async def fake_synth(self, text, voice, path, rate=0, pitch="+0Hz"):
        calls.append((text, voice))
        if text == "boom":
            raise RuntimeError("tts down")
        open(path, "wb").write(b"mp3")

    monkeypatch.setattr(TTSService, "synthesize", fake_synth)
    segments = [
        {"translated_text": "one", "start_time": "00:01", "end_time": "00:02"},
        {"translated_text": "   ", "start_time": "00:03", "end_time": "00:04"},
        {"translated_text": "boom", "start_time": "00:05", "end_time": "00:06"},
        {"translated_text": "two", "start_time": "00:07", "end_time": "00:08"},
    ]
    clips = asyncio.run(TTSService(str(tmp_path)).generate_segments(segments, "marathi", "male"))
    assert [c.text for c in clips] == ["one", "two"]          # order kept, empty + failed skipped
    assert clips[1].start_time == "00:07"
    assert all(voice == "mr-IN-ManoharNeural" for _, voice in calls)


def test_each_speaker_gets_a_voice_of_their_gender():
    from services.tts_service import assign_voices
    segments = [
        {"speaker": "S1", "speaker_gender": "male"},
        {"speaker": "S2", "speaker_gender": "female"},
        {"speaker": "S3", "speaker_gender": "male"},
        {"speaker": "S1", "speaker_gender": "male"},
        {"speaker": "", "speaker_gender": "unknown"},          # falls back to the video default
    ]
    v = assign_voices(segments, "hindi", "female")
    assert [c.voice for c in v] == ["hi-IN-MadhurNeural", "hi-IN-SwaraNeural", "hi-IN-MadhurNeural",
                                    "hi-IN-MadhurNeural", "hi-IN-SwaraNeural"]
    assert v[0].pitch == v[3].pitch == "+0Hz"                    # same speaker, same pitch
    assert v[2].pitch != v[0].pitch                              # second man sounds different


def test_revoice_replaces_only_on_success(tmp_path, monkeypatch):
    from services.tts_service import AudioSegment

    async def fake_synth(self, text, voice, path, rate=0, pitch="+0Hz"):
        if text == "fails":
            raise RuntimeError("tts down")
        open(path, "w", encoding="utf-8").write(f"{text}|{rate}")

    monkeypatch.setattr(TTSService, "synthesize", fake_synth)
    a, b = str(tmp_path / "a.mp3"), str(tmp_path / "b.mp3")
    open(a, "w").write("old a"); open(b, "w").write("old b")
    clips = [AudioSegment("long line", a, "0", "1", index=0), AudioSegment("other", b, "2", "3", index=1)]
    changed = asyncio.run(TTSService(str(tmp_path)).revoice(clips, {0: "short", 1: "fails"}, {0: 15}))
    assert [c.index for c in changed] == [0]
    assert open(a).read() == "short|15" and clips[0].text == "short" and clips[0].rate == 15
    assert open(b).read() == "old b" and clips[1].text == "other"        # failure keeps the old clip


def test_synthesize_retries_then_raises(tmp_path, monkeypatch):
    import services.tts_service as tts
    attempts = []

    class Broken:
        def __init__(self, text, voice, **kw):
            pass

        async def save(self, path):
            attempts.append(1)
            raise ConnectionError("dropped")

    async def no_wait(_):
        return None

    monkeypatch.setattr(tts.edge_tts, "Communicate", Broken)
    monkeypatch.setattr(tts.asyncio, "sleep", no_wait)
    with pytest.raises(RuntimeError):
        asyncio.run(TTSService(str(tmp_path)).synthesize("x", "v", str(tmp_path / "a.mp3")))
    assert len(attempts) == tts.TTS_RETRIES


# ── Storage helpers ──────────────────────────────────────────────────────────

def test_safe_filename():
    assert safe_filename("my video (final).mp4") == "my_video_final.mp4"
    assert safe_filename("../../etc/passwd") == "passwd"
    assert safe_filename("") == "video.mp4"
    assert safe_filename("मराठी व्हिडिओ.mp4") == "video.mp4"
    assert safe_filename("C:\\Users\\me\\clip.MOV") == "clip.MOV"


def test_public_url_is_encoded(monkeypatch):
    monkeypatch.setattr(settings, "R2_PUBLIC_URL", "https://pub.r2.dev/")
    assert S3Service().public_url("uploads/u/1/a b.mp4") == "https://pub.r2.dev/uploads/u/1/a%20b.mp4"
    monkeypatch.setattr(settings, "R2_PUBLIC_URL", "")
    assert S3Service().public_url("x") is None


def test_key_from_url(monkeypatch):
    monkeypatch.setattr(settings, "R2_BUCKET_NAME", "nativity")
    assert key_from_url("outputs/j/a.mp4") == "outputs/j/a.mp4"
    assert key_from_url("https://pub.r2.dev/outputs/j/a%20b.mp4") == "outputs/j/a b.mp4"
    assert key_from_url("https://acc.r2.cloudflarestorage.com/nativity/outputs/j/w.mp4?X-Amz=1") == "outputs/j/w.mp4"


def test_presigned_upload_keys_are_unique_per_user(monkeypatch):
    for name, value in (("R2_ACCOUNT_ID", "a"), ("R2_ACCESS_KEY_ID", "b"),
                        ("R2_SECRET_ACCESS_KEY", "c"), ("R2_BUCKET_NAME", "bucket")):
        monkeypatch.setattr(settings, name, value)

    class Client:
        def generate_presigned_url(self, op, Params, ExpiresIn):
            return f"https://signed/{Params['Key']}"

    svc = S3Service(client=Client())
    a = svc.generate_presigned_upload_url("user_1", "clip.mp4")
    b = svc.generate_presigned_upload_url("user_1", "clip.mp4")
    assert a["file_key"] != b["file_key"]                       # regression: same name used to overwrite
    assert a["file_key"].startswith("uploads/user_1/") and a["file_key"].endswith("/clip.mp4")


# ── Job lifecycle ────────────────────────────────────────────────────────────

@pytest.fixture
def jobs(tmp_path):
    return JobService(db=FakeDB(), storage=FakeStorage(str(tmp_path)))


def test_failure_keeps_job_details(jobs):
    """Regression: failing a job used to blank its language and file name."""
    job_id = jobs.create_job("u1", "uploads/u1/x/a.mp4", "tamil")
    jobs.fail_job(job_id, "Gemini quota exceeded")
    row = jobs.db.get_job(job_id)
    assert row["status"] == "failed"
    assert row["target_language"] == "tamil" and row["input_file"] == "uploads/u1/x/a.mp4"
    assert row["error_message"] == "Gemini quota exceeded"


def test_stale_job_is_marked_failed(jobs):
    job_id = jobs.create_job("u1", "k", "hindi")
    old = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
    jobs.db.videos[job_id]["updated_at"] = old
    row = jobs.get_job(job_id)
    assert row["status"] == "failed"
    assert jobs.db.videos[job_id]["status"] == "failed"


def test_fresh_and_finished_jobs_are_not_touched(jobs):
    running = jobs.create_job("u1", "k", "hindi")
    assert jobs.get_job(running)["status"] == "pending"
    done = jobs.create_job("u1", "k", "hindi")
    jobs.complete_job(done, output_s3_key="outputs/x.mp4", results={})
    jobs.db.videos[done]["updated_at"] = "2020-01-01T00:00:00Z"
    assert jobs.get_job(done)["status"] == "complete"


def test_heartbeat_keeps_job_alive(jobs):
    job_id = jobs.create_job("u1", "k", "hindi")
    with jobs.heartbeat(job_id, interval_s=0.05):
        time.sleep(0.3)
    assert jobs.db.touches >= 2


def test_update_never_raises(jobs):
    jobs.update("missing-job", progress=10)   # FakeDB raises KeyError; must be swallowed


def test_job_response_includes_fresh_results(jobs):
    job_id = jobs.create_job("u1", "k", "hindi")
    jobs.complete_job(job_id, output_s3_key="outputs/j/v.mp4", whatsapp_s3_key="outputs/j/w.mp4",
                      results={"segments": [{"translated_text": "a"}], "segments_count": 1,
                               "cultural_analysis": [{"type": "idiom"}]})
    response = jobs.job_response(jobs.get_job(job_id))
    assert response["status"] == "complete"
    assert response["results"]["output_url"] == "https://cdn.test/outputs/j/v.mp4"
    assert response["results"]["whatsapp_url"] == "https://cdn.test/outputs/j/w.mp4"
    assert response["results"]["segments"] == [{"translated_text": "a"}]
    # the result card's Cultural Insights reads analysis.cultural_analysis
    assert response["results"]["analysis"]["cultural_analysis"] == [{"type": "idiom"}]
