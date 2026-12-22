"""
End-to-end pipelines with real FFmpeg on generated media. Only Gemini,
edge-tts, R2 and Postgres are faked.
"""

import pytest

import tasks
from conftest import HAS_FFMPEG, make_video
from services.ffmpeg_service import ffmpeg_service

pytestmark = [pytest.mark.media, pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg not installed")]

SEGMENTS = [
    {"start_time": "00:01", "end_time": "00:03", "original_text": "Hello there", "translated_text": "नमस्ते दोस्तों"},
    {"start_time": "00:04.5", "end_time": "00:06", "original_text": "Piece of cake", "translated_text": "बाएं हाथ का खेल"},
]


def analysis(segments=SEGMENTS):
    return {"segments": [dict(s) for s in segments], "cultural_report": {"idioms_adapted": 1},
            "cultural_analysis": [{"timestamp": "00:04", "type": "idiom"}],
            "tts_instructions": {"recommended_voice_gender": "male"}}


@pytest.fixture
def uploaded(tmp_path, fake_db, fake_storage):
    """A user's upload sitting in fake R2."""
    video = make_video(str(tmp_path / "src.mp4"), seconds=8)
    key = fake_storage.put("uploads/u1/abc/talk.mp4", video)
    return key


def start(fake_db, key, job_type="localization"):
    job_id = "job-" + job_type
    fake_db.create_job(job_id, "u1", key, "hindi", job_type)
    return job_id


def test_full_localization_produces_all_outputs(uploaded, fake_db, fake_storage, tts_tones, monkeypatch):
    monkeypatch.setattr(tasks.gemini_service, "analyze_video", lambda **kw: analysis())
    job_id = start(fake_db, uploaded)
    tasks.run_localization(job_id, "u1", uploaded, "hindi")

    row = fake_db.videos[job_id]
    assert row["status"] == "complete", row["error_message"]
    assert row["segments_count"] == 2 and row["words_localized"] == 6
    out = fake_storage.objects[row["output_s3_key"]]
    assert ffmpeg_service.probe(out)["duration"] == pytest.approx(8.0, abs=0.2)
    assert row["dub_audio_s3_key"] in fake_storage.objects
    vtt = open(fake_storage.objects[row["subtitle_s3_key"]], encoding="utf-8").read()
    assert vtt.startswith("WEBVTT") and "00:00:04.500 --> 00:00:06.000" in vtt
    assert row["whatsapp_url"] is None            # small output, no WhatsApp copy needed


def test_gemini_failure_fails_the_job(uploaded, fake_db, tts_tones, monkeypatch):
    """Regression: a quota error used to slip through and crash later with a confusing message."""
    monkeypatch.setattr(tasks.gemini_service, "analyze_video",
                        lambda **kw: {"error": "Gemini quota exceeded. Please try again in a few minutes."})
    job_id = start(fake_db, uploaded)
    tasks.run_localization(job_id, "u1", uploaded, "hindi")
    row = fake_db.videos[job_id]
    assert row["status"] == "failed"
    assert "quota" in row["error_message"]


def test_video_without_speech_fails_cleanly(uploaded, fake_db, tts_tones, monkeypatch):
    monkeypatch.setattr(tasks.gemini_service, "analyze_video", lambda **kw: analysis(segments=[]))
    job_id = start(fake_db, uploaded)
    tasks.run_localization(job_id, "u1", uploaded, "hindi")
    assert "No speech" in fake_db.videos[job_id]["error_message"]


def test_tts_total_failure_fails_the_job(uploaded, fake_db, monkeypatch):
    from services.tts_service import TTSService

    async def broken(self, text, voice, path):
        raise RuntimeError("edge-tts down")

    monkeypatch.setattr(TTSService, "synthesize", broken)
    monkeypatch.setattr(tasks.gemini_service, "analyze_video", lambda **kw: analysis())
    job_id = start(fake_db, uploaded)
    tasks.run_localization(job_id, "u1", uploaded, "hindi")
    assert "Voice generation failed" in fake_db.videos[job_id]["error_message"]


def test_url_rejection_falls_back_to_upload(uploaded, fake_db, tts_tones, monkeypatch):
    calls = []

    def fake_analyze(**kw):
        calls.append(kw)
        if kw.get("video_url"):
            return {"error": "Gemini request failed: 400 INVALID_ARGUMENT"}
        return analysis()

    monkeypatch.setattr(tasks.gemini_service, "analyze_video", fake_analyze)
    job_id = start(fake_db, uploaded)
    tasks.run_localization(job_id, "u1", uploaded, "hindi")
    assert fake_db.videos[job_id]["status"] == "complete"
    assert calls[0].get("video_url") and calls[1].get("video_path")


def test_missing_public_url_fails(fake_db, fake_storage, monkeypatch):
    job_id = start(fake_db, "uploads/u1/x/not-there.mp4")
    tasks.run_localization(job_id, "u1", "uploads/u1/x/not-there.mp4", "hindi")
    assert "R2_PUBLIC_URL" in fake_db.videos[job_id]["error_message"]


def test_audio_dub_pipeline(uploaded, fake_db, fake_storage, tts_tones, monkeypatch):
    monkeypatch.setattr(tasks.gemini_service, "analyze_audio", lambda path, target_language: analysis())
    job_id = start(fake_db, uploaded, "audio_dub")
    tasks.run_audio_localization(job_id, "u1", uploaded, "hindi")
    row = fake_db.videos[job_id]
    assert row["status"] == "complete", row["error_message"]
    assert row["dub_audio_s3_key"] == row["output_s3_key"]
    assert row["output_s3_key"].endswith(".aac")


@pytest.mark.slow
def test_long_video_is_analyzed_in_chunks_with_absolute_times(tmp_path, fake_db, fake_storage, tts_tones, monkeypatch):
    video = make_video(str(tmp_path / "long.mp4"), seconds=300)
    key = fake_storage.put("uploads/u1/abc/long.mp4", video)
    monkeypatch.setattr(tasks, "CHUNK_THRESHOLD_S", 100.0)
    monkeypatch.setattr(tasks, "CHUNK_TARGET_S", 120.0)
    seen_context = []

    def per_chunk(**kw):
        seen_context.append(kw.get("continuation_context"))
        return analysis([{"start_time": "00:10", "end_time": "00:12", "original_text": "line",
                          "translated_text": "पंक्ति"}])

    monkeypatch.setattr(tasks.gemini_service, "analyze_video", per_chunk)
    result = tasks.analyze_in_chunks(video, "hindi", str(tmp_path))
    starts = [s["start_time"] for s in result["segments"]]
    # 300s in ~120s chunks -> parts start at 0, 120, 240; each line is shifted by its part's offset
    assert starts == ["00:10.00", "02:10.00", "04:10.00"]
    assert seen_context == [None, "line", "line"]          # each part gets the previous part's tail


def test_shorts_generation_cuts_valid_clips(tmp_path, fake_db, fake_storage, monkeypatch):
    video = make_video(str(tmp_path / "v.mp4"), seconds=10, keyint=25)
    key = fake_storage.put("outputs/src/localized_hindi.mp4", video)
    monkeypatch.setattr(tasks.gemini_service, "generate_shorts_suggestions", lambda url, n, d: {"clips": [
        {"title": "Good", "start_time_s": 1, "end_time_s": 4},
        {"title": "Past the end", "start_time_s": 12, "end_time_s": 20},
        {"title": "Backwards", "start_time_s": 5, "end_time_s": 3},
    ]})
    assert tasks.generate_shorts("src", "u1", key, 3) == 1
    short = next(iter(fake_db.shorts.values()))
    assert short["title"] == "Good" and short["s3_key"] in fake_storage.objects


def test_build_vtt_skips_empty_lines():
    vtt = tasks.build_vtt([{"start_time": "00:01", "end_time": "00:02", "translated_text": "a"},
                           {"start_time": "00:03", "end_time": "00:04", "translated_text": ""},
                           {"start_time": "61:00", "end_time": "61:02.5", "translated_text": "b"}])
    assert vtt.split("\n")[:5] == ["WEBVTT", "", "1", "00:00:01.000 --> 00:00:02.000", "a"]
    assert "01:01:00.000 --> 01:01:02.500" in vtt


def test_fragmented_mp4_upload_is_dubbed(tmp_path, fake_db, fake_storage, tts_tones, monkeypatch):
    """Regression: a fragmented MP4 (screen recorders, browser recordings) timed out being read over HTTP."""
    from conftest import ffmpeg
    plain = make_video(str(tmp_path / "plain.mp4"), seconds=8)
    fragmented = str(tmp_path / "fragmented.mp4")
    ffmpeg("-i", plain, "-c", "copy", "-movflags", "frag_keyframe+empty_moov", fragmented)
    key = fake_storage.put("uploads/u1/abc/recording.mp4", fragmented)
    monkeypatch.setattr(tasks.gemini_service, "analyze_video", lambda **kw: analysis())
    job_id = start(fake_db, key)
    tasks.run_localization(job_id, "u1", key, "hindi")
    row = fake_db.videos[job_id]
    assert row["status"] == "complete", row["error_message"]
    assert ffmpeg_service.probe(fake_storage.objects[row["output_s3_key"]])["duration"] == pytest.approx(8.0, abs=0.3)
