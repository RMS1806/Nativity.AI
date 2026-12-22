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
            "source_language": "english", "source_language_confidence": 0.95,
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
    monkeypatch.setattr(tasks.gemini_service, "analyze_audio", lambda path, target_language, source_language=None: analysis())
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
    monkeypatch.setattr(tasks, "ANALYSIS_ATTEMPTS", 1)      # this test is about merging parts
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


def test_long_lines_are_tightened_then_voiced_faster(tmp_path, fake_db, fake_storage, tts_tones, monkeypatch):
    """Too long for its slot: Gemini shortens it, the script follows, and the voice speeds up only what is left."""
    long_line = "ब" * 60                       # fake voice: 0.08 s a character -> 4.8 s
    segments = [
        {"start_time": 1.0, "end_time": 3.0, "original_text": "a", "translated_text": long_line,
         "speaker": "S1", "speaker_gender": "male"},
        {"start_time": 3.5, "end_time": 5.0, "original_text": "b", "translated_text": "ठीक है",
         "speaker": "S2", "speaker_gender": "female"},
    ]
    asked = []

    def shorten(lines, language):
        asked.append(lines)
        return {lines[0]["id"]: "ब" * 32}       # 2.56 s: still a little long for the 2.35 s room

    voiced = []
    from services.tts_service import TTSService
    original = TTSService.synthesize

    async def record(self, text, voice, path, rate=0, pitch="+0Hz"):
        voiced.append((len(text), voice, rate))
        await original(self, text, voice, path, rate=rate, pitch=pitch)

    monkeypatch.setattr(TTSService, "synthesize", record)
    monkeypatch.setattr(tasks.gemini_service, "analyze_video", lambda **kw: analysis(segments))
    monkeypatch.setattr(tasks.gemini_service, "shorten_lines", shorten)
    key = fake_storage.put("uploads/u1/abc/talk.mp4", make_video(str(tmp_path / "v.mp4"), seconds=8))
    job_id = start(fake_db, key)
    tasks.run_localization(job_id, "u1", key, "hindi")

    row = fake_db.videos[job_id]
    assert row["status"] == "complete", row["error_message"]
    assert [l["id"] for l in asked[0]] == [0]                 # only the long line was sent
    assert asked[0][0]["seconds_max"] == pytest.approx(2.35, abs=0.05)
    script = __import__("json").loads(row["draft_segments"]) if isinstance(row["draft_segments"], str) else row["draft_segments"]
    assert script[0]["translated_text"] == "ब" * 32            # subtitles follow the shorter line
    assert script[0]["start_time"] == "00:01.00"               # decimal seconds stored as MM:SS.ss
    assert (32, "hi-IN-MadhurNeural", 10) in voiced            # the leftover 9% is spoken faster
    assert any(v == "hi-IN-SwaraNeural" for _, v, _ in voiced)  # the woman gets a female voice


def test_failed_shortening_keeps_the_line(tmp_path, fake_db, fake_storage, tts_tones, monkeypatch):
    segments = [{"start_time": 1.0, "end_time": 2.0, "original_text": "a", "translated_text": "ब" * 50}]
    monkeypatch.setattr(tasks.gemini_service, "analyze_video", lambda **kw: analysis(segments))
    monkeypatch.setattr(tasks.gemini_service, "shorten_lines", lambda lines, language: {"error": "quota"})
    key = fake_storage.put("uploads/u1/abc/talk.mp4", make_video(str(tmp_path / "v.mp4"), seconds=6))
    job_id = start(fake_db, key)
    tasks.run_localization(job_id, "u1", key, "hindi")
    row = fake_db.videos[job_id]
    assert row["status"] == "complete", row["error_message"]


def test_shorts_run_is_a_job_with_progress_and_failure(tmp_path, fake_db, fake_storage, monkeypatch):
    key = fake_storage.put("outputs/src/v.mp4", make_video(str(tmp_path / "v.mp4"), seconds=20, keyint=25))
    sent = []

    def suggest(path, n, d):
        sent.append(ffmpeg_service.probe(path))
        return {"clips": [{"title": "Best bit", "start_time_s": 2, "end_time_s": 8}]}

    monkeypatch.setattr(tasks.gemini_service, "generate_shorts_suggestions", suggest)
    fake_db.create_job("run1", "u1", key, "original", "shorts", source_job_id="src")
    tasks.run_shorts_generation("run1", "src", "u1", key, 3)
    assert fake_db.videos["run1"]["status"] == "complete"
    assert sent[0]["height"] == 360                                # Gemini gets the light copy
    assert len(fake_db.shorts) == 1

    monkeypatch.setattr(tasks.gemini_service, "generate_shorts_suggestions", lambda p, n, d: {"clips": []})
    fake_db.create_job("run2", "u1", key, "original", "shorts", source_job_id="src")
    tasks.run_shorts_generation("run2", "src", "u1", key, 3)
    assert fake_db.videos["run2"]["status"] == "failed"
    assert "No clear standalone moments" in fake_db.videos["run2"]["error_message"]


@pytest.mark.parametrize("job_type", ["localization", "audio_dub"])
def test_review_then_voice_the_approved_script(job_type, uploaded, fake_db, fake_storage, tts_tones, monkeypatch):
    monkeypatch.setattr(tasks.gemini_service, "analyze_video", lambda **kw: analysis())
    monkeypatch.setattr(tasks.gemini_service, "analyze_audio", lambda *a, **kw: analysis())
    job_id = start(fake_db, uploaded, job_type)
    runner = tasks.run_localization if job_type == "localization" else tasks.run_audio_localization
    runner(job_id, "u1", uploaded, "hindi", True)
    row = fake_db.videos[job_id]
    assert row["status"] == "review" and row["output_s3_key"] is None
    draft = __import__("json").loads(row["draft_segments"])
    assert all(s["speaker_gender"] == "male" for s in draft)      # video default written onto each line

    draft[1]["translated_text"] = "आसान"
    fake_db.approve_script(job_id, draft)
    tasks.run_after_review(job_id, "u1")
    row = fake_db.videos[job_id]
    assert row["status"] == "complete", row["error_message"]
    assert __import__("json").loads(row["draft_segments"])[1]["translated_text"] == "आसान"
    assert row["output_s3_key"] in fake_storage.objects


def test_unsure_language_pauses_for_the_creator(uploaded, fake_db, tts_tones, monkeypatch):
    unsure = dict(analysis(), source_language="tamil", source_language_confidence=0.3)
    monkeypatch.setattr(tasks.gemini_service, "analyze_video", lambda **kw: unsure)
    job_id = start(fake_db, uploaded)
    tasks.run_localization(job_id, "u1", uploaded, "hindi")          # no review asked for
    row = fake_db.videos[job_id]
    assert row["status"] == "review"
    report = __import__("json").loads(row["cultural_report"])
    assert report["source_language"] == "tamil" and report["source_unsure"] and not report["review_requested"]


def test_named_language_is_passed_to_gemini_and_trusted(uploaded, fake_db, tts_tones, monkeypatch):
    seen = []

    def analyze(**kw):
        seen.append(kw.get("source_language"))
        return dict(analysis(), source_language="marathi", source_language_confidence=1.0)

    monkeypatch.setattr(tasks.gemini_service, "analyze_video", analyze)
    job_id = start(fake_db, uploaded)
    tasks.run_localization(job_id, "u1", uploaded, "hindi", False, "marathi")
    assert seen == ["marathi"] and fake_db.videos[job_id]["status"] == "complete"


def test_video_already_in_the_target_language_fails_clearly(uploaded, fake_db, tts_tones, monkeypatch):
    same = dict(analysis(), source_language="hindi", source_language_confidence=0.9)
    monkeypatch.setattr(tasks.gemini_service, "analyze_video", lambda **kw: same)
    job_id = start(fake_db, uploaded)
    tasks.run_localization(job_id, "u1", uploaded, "hindi")
    row = fake_db.videos[job_id]
    assert row["status"] == "failed" and "already in Hindi" in row["error_message"]


def test_incomplete_answers_are_asked_again_and_the_best_kept(monkeypatch):
    """Regression: Gemini answered a 4-minute part with 3 lines in the first 13 s and the dub missed the rest."""
    def lines(*spans):
        return {"segments": [{"start_time": a, "end_time": b, "translated_text": "x"} for a, b in spans]}
    answers = [lines((0, 5), (5, 13)),                                  # stops after 13 s
               lines(*[(i * 10, i * 10 + 8) for i in range(12)])]       # covers the whole part
    calls = []
    result = tasks._complete_analysis(lambda: calls.append(1) or answers[len(calls) - 1], 120.0, "part 1/3")
    assert len(calls) == 2 and len(result["segments"]) == 12

    # Lines timed past the end are asked again, and dropped from the answer that is kept.
    late = lines(*[(i * 10, i * 10 + 8) for i in range(12)], (140, 150))
    calls.clear()
    result = tasks._complete_analysis(lambda: calls.append(1) or late, 120.0, "part 3/3")
    assert len(calls) == tasks.ANALYSIS_ATTEMPTS and all(s["start_time"] < 120 for s in result["segments"])

    # An error on a later try keeps the best answer so far; on the first try it is returned.
    seq = [lines((0, 5)), {"error": "overloaded"}]
    calls.clear()
    assert tasks._complete_analysis(lambda: calls.append(1) or seq[len(calls) - 1], 60.0, "x")["segments"]
    assert "error" in tasks._complete_analysis(lambda: {"error": "down"}, 60.0, "x")


def test_fragmented_upload_is_stored_back_as_a_normal_mp4(tmp_path, fake_db, fake_storage, tts_tones, monkeypatch):
    from conftest import ffmpeg
    plain = make_video(str(tmp_path / "plain.mp4"), seconds=6)
    fragmented = str(tmp_path / "frag.mp4")
    ffmpeg("-i", plain, "-c", "copy", "-movflags", "frag_keyframe+empty_moov", fragmented)
    assert ffmpeg_service.is_fragmented_mp4(fragmented) and not ffmpeg_service.is_fragmented_mp4(plain)
    key = fake_storage.put("uploads/u1/abc/rec.mp4", fragmented)
    monkeypatch.setattr(tasks.gemini_service, "analyze_video", lambda **kw: analysis())
    job_id = start(fake_db, key)
    tasks.run_localization(job_id, "u1", key, "hindi")
    assert fake_db.videos[job_id]["status"] == "complete"
    stored = fake_storage.objects[key]
    assert not ffmpeg_service.is_fragmented_mp4(stored)
    assert ffmpeg_service.probe(stored)["duration"] == pytest.approx(6.0, abs=0.2)

