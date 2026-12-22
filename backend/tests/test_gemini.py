"""Gemini service: retries, error shape, JSON parsing, file cleanup."""

import json
from types import SimpleNamespace

import pytest

from services.gemini_service import GeminiService, build_analysis_prompt

ANALYSIS = {"segments": [{"start_time": "00:01", "end_time": "00:03", "original_text": "hi",
                          "translated_text": "नमस्ते"}],
            "tts_instructions": {"recommended_voice_gender": "male"}}


class FakeModels:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0
        self.models_used = []

    def generate_content(self, model, contents, config):
        self.calls += 1
        self.models_used.append(model)
        outcome = self.outcomes.pop(0) if self.outcomes else self.last
        self.last = outcome
        if isinstance(outcome, Exception):
            raise outcome
        return SimpleNamespace(text=outcome if isinstance(outcome, str) else json.dumps(outcome))


class FakeFiles:
    def __init__(self):
        self.deleted = []

    def upload(self, file, config=None):
        return SimpleNamespace(name="files/abc", state=SimpleNamespace(name="ACTIVE"))

    def get(self, name):
        return SimpleNamespace(name=name, state=SimpleNamespace(name="ACTIVE"))

    def delete(self, name):
        self.deleted.append(name)


def service(*outcomes, fallbacks=()):
    client = SimpleNamespace(models=FakeModels(outcomes), files=FakeFiles())
    return GeminiService(client=client, model="main", fallback_models=list(fallbacks), retry_delay=0), client


def test_unconfigured_service_returns_error():
    svc = GeminiService(client=None)
    svc.client = None
    assert "error" in svc.analyze_video(video_url="http://x/v.mp4")
    assert "error" in svc.generate_metadata("text", "hindi")


def test_quota_exhaustion_returns_error_dict():
    """Regression: quota errors used to return {'status': 'failed'} with no 'error' key,
    so the pipeline carried on with zero segments."""
    svc, client = service(Exception("429 RESOURCE_EXHAUSTED: quota"))
    result = svc.analyze_video(video_url="http://x/v.mp4")
    assert "error" in result and "quota" in result["error"].lower()
    assert client.models.calls == 1          # a quota won't clear in seconds: no same-model retry


def test_overload_retries_then_reports_friendly_error():
    svc, client = service(Exception("503 UNAVAILABLE high demand"))
    result = svc.analyze_video(video_url="http://x/v.mp4")
    assert result["error"] == "Gemini is overloaded right now. Please try again in a few minutes."
    assert client.models.calls == 2          # ATTEMPTS_PER_MODEL


def test_transient_error_then_success():
    svc, client = service(Exception("503 UNAVAILABLE"), ANALYSIS)
    result = svc.analyze_video(video_url="http://x/v.mp4", target_language="hindi")
    assert "error" not in result
    assert result["segments"][0]["translated_text"] == "नमस्ते"
    assert result["target_language"] == "hindi"
    assert client.models.calls == 2


def test_falls_back_to_next_model_when_overloaded():
    svc, client = service(Exception("503 UNAVAILABLE"), Exception("503 UNAVAILABLE"), ANALYSIS,
                          fallbacks=["lite", "other"])
    assert "error" not in svc.analyze_video(video_url="http://x/v.mp4")
    assert client.models.models_used == ["main", "main", "lite"]


def test_quota_and_missing_models_skip_straight_to_next():
    svc, client = service(Exception("429 quota"), Exception("404 NOT_FOUND model"), ANALYSIS,
                          fallbacks=["gone", "lite"])
    assert "error" not in svc.analyze_video(video_url="http://x/v.mp4")
    assert client.models.models_used == ["main", "gone", "lite"]


def test_fallback_list_has_no_duplicates():
    svc, _ = service(fallbacks=["main", "lite", "lite"])
    assert svc.models == ["main", "lite"]


def test_non_retryable_error_fails_fast():
    svc, client = service(Exception("400 INVALID_ARGUMENT: bad url"), fallbacks=["lite"])
    result = svc.analyze_video(video_url="http://x/v.mp4")
    assert "400" in result["error"]
    assert client.models.calls == 1          # a bad request fails on every model: don't try others


def test_unreadable_json_is_asked_again_then_reported():
    svc, client = service("this is not json", fallbacks=["backup"])
    assert "could not be read" in svc.analyze_video(video_url="http://x/v.mp4")["error"]
    assert client.models.models_used == ["main", "main", "backup", "backup"]     # asked again, then next model


def test_unreadable_json_then_a_good_answer_succeeds():
    svc, client = service("{broken", ANALYSIS)
    assert svc.analyze_video(video_url="http://x/v.mp4")["segments"][0]["translated_text"] == "नमस्ते"
    assert client.models.calls == 2


def test_trailing_commas_are_repaired():
    """Regression: a fallback model answered with a stray comma before } and the whole dub failed."""
    slipped = '{"segments": [{"start_time": 1.0, "translated_text": "a, }b",},], "x": {"y": [1, 2,],},}'
    svc, client = service(slipped)
    result = svc.analyze_video(video_url="http://x/v.mp4")
    assert result["segments"][0]["translated_text"] == "a, }b"     # commas inside text are untouched
    assert result["x"] == {"y": [1, 2]} and client.models.calls == 1


def test_fenced_json_is_accepted():
    svc, _ = service("```json\n" + json.dumps(ANALYSIS) + "\n```")
    assert svc.analyze_video(video_url="http://x/v.mp4")["segments"]


def test_uploaded_file_is_deleted_after_analysis(tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    svc, client = service(ANALYSIS)
    assert "error" not in svc.analyze_video(video_path=str(video))
    assert client.files.deleted == ["files/abc"]


def test_audio_analysis_deletes_file_even_on_failure(tmp_path):
    audio = tmp_path / "a.m4a"
    audio.write_bytes(b"x")
    svc, client = service(Exception("400 bad"))
    assert "error" in svc.analyze_audio(str(audio))
    assert client.files.deleted == ["files/abc"]


def test_missing_media_is_an_error():
    svc, _ = service(ANALYSIS)
    assert "error" in svc.analyze_video()


def test_metadata_success_and_incomplete():
    svc, _ = service({"title": "शीर्षक", "description": "d", "tags": ["a"]})
    assert svc.generate_metadata("text", "hindi")["language"] == "hindi"
    svc, _ = service({"description": "no title"})
    assert "error" in svc.generate_metadata("text", "hindi")


def test_shorts_use_the_fallback_chain():
    svc, client = service(Exception("429 quota"), {"clips": []}, fallbacks=["lite"])
    assert svc.generate_shorts_suggestions("http://x/v.mp4", 3, 120) == {"clips": []}
    assert client.models.models_used == ["main", "lite"]


def test_shorts_returns_only_valid_clips():
    svc, _ = service({"clips": [{"title": "a", "start_time_s": 1, "end_time_s": 50}, "junk"]})
    assert svc.generate_shorts_suggestions("http://x/v.mp4", 3, 120) == {
        "clips": [{"title": "a", "start_time_s": 1, "end_time_s": 50}]}


def test_prompt_mentions_language_and_context():
    prompt = build_analysis_prompt("tamil", continuation_context="last words")
    assert "Tamil (தமிழ்)" in prompt
    assert "last words" in prompt
    assert "first_speech_offset" not in prompt


def test_shorten_lines_keeps_only_valid_answers():
    svc, client = service({"lines": [{"id": 3, "text": "छोटा"}, {"id": 99, "text": "not asked"},
                                     {"id": 5, "text": "  "}]})
    out = svc.shorten_lines([{"id": 3, "text": "बहुत लंबी पंक्ति", "seconds_now": 4.2, "seconds_max": 2.9},
                             {"id": 5, "text": "दूसरी", "seconds_now": 3, "seconds_max": 2}], "hindi")
    assert out == {3: "छोटा"}
    assert client.models.calls == 1                       # one request for all lines


def test_shorten_lines_reports_errors():
    svc, _ = service(RuntimeError("400 bad request"))
    assert "error" in svc.shorten_lines([{"id": 1, "text": "x", "seconds_now": 3, "seconds_max": 2}], "hindi")


def test_analysis_prompt_asks_for_decimal_times_and_speakers():
    prompt = build_analysis_prompt("hindi")
    assert "decimal seconds" in prompt and "speaker_gender" in prompt


def test_every_language_asks_for_everyday_speech():
    from config import LANGUAGES
    for code in LANGUAGES:
        prompt = build_analysis_prompt(code)
        assert "LANGUAGE STYLE" in prompt and LANGUAGES[code]["style"].rstrip(".") in prompt, code
    assert "आवश्यक" in build_analysis_prompt("hindi")      # concrete examples for Hindi


def test_shorten_lines_accepts_string_ids_and_a_bare_list():
    svc, _ = service([{"id": "3", "text": "छोटा"}, {"id": "4", "translated_text": "और"}])
    out = svc.shorten_lines([{"id": 3, "text": "a", "seconds_now": 3, "seconds_max": 2},
                             {"id": 4, "text": "b", "seconds_now": 3, "seconds_max": 2}], "hindi")
    assert out == {3: "छोटा", 4: "और"}


def test_prompt_asks_for_every_line_and_no_unused_fields():
    prompt = build_analysis_prompt("hindi")
    assert "COMPLETE TRANSCRIPT" in prompt and "cultural_adaptation" not in prompt and "on_screen_text" not in prompt

