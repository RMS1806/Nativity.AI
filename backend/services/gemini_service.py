"""
Gemini service: video/audio analysis with cultural transcreation, YouTube
metadata, and Shorts clip suggestions.

Every public method returns a dict. On failure the dict has an "error" key,
so callers only ever need to check `"error" in result`.
"""

import json
import time
from pathlib import Path
from typing import List, Optional

from google import genai
from google.genai import types

from config import settings, language_display, language_style

ATTEMPTS_PER_MODEL = 2
INITIAL_RETRY_DELAY_SECONDS = 10   # wait 10s before retrying the same model
API_TIMEOUT_SECONDS = 180
FILE_POLL_SECONDS = 2
FILE_POLL_TIMEOUT_SECONDS = 600

_QUOTA_MARKERS = ("resourceexhausted", "resource_exhausted", "429", "quota")
_TRANSIENT_MARKERS = ("503", "500", "serviceunavailable", "unavailable", "overloaded",
                      "deadline", "timeout", "timed out")


class GeminiError(Exception):
    """A Gemini call failed after retries (or could not be retried)."""


def _is_quota(err: Exception) -> bool:
    text = str(err).lower()
    return any(marker in text for marker in _QUOTA_MARKERS)


def _is_transient(err: Exception) -> bool:
    if isinstance(err, TimeoutError):
        return True
    text = str(err).lower()
    return any(marker in text for marker in _TRANSIENT_MARKERS)


def _is_missing_model(err: Exception) -> bool:
    text = str(err).lower()
    return "404" in text or "not found" in text or "not_found" in text


def _drop_trailing_commas(raw: str) -> str:
    """Remove commas right before a closing } or ] (outside strings): the commonest slip in model JSON."""
    out, in_string, escaped, i = [], False, False, 0
    while i < len(raw):
        ch = raw[i]
        if in_string:
            escaped = not escaped and ch == "\\"
            if ch == '"' and not escaped:
                in_string = False
        elif ch == '"':
            in_string = True
        elif ch == ",":
            j = i + 1
            while j < len(raw) and raw[j] in " \t\r\n":
                j += 1
            if j < len(raw) and raw[j] in "}]":
                i += 1
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def _parse_json(text: str) -> dict:
    """Parse a JSON response, tolerating a ```json fence around it and trailing commas."""
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[-1]
        raw = raw[: raw.rfind("```")] if raw.rstrip().endswith("```") else raw
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return json.loads(_drop_trailing_commas(raw))


class GeminiService:

    def __init__(self, client=None, model: Optional[str] = None, fallback_models: Optional[List[str]] = None,
                 retry_delay: float = INITIAL_RETRY_DELAY_SECONDS):
        self.model = model or settings.GEMINI_MODEL
        fallbacks = settings.GEMINI_FALLBACK_MODELS if fallback_models is None else fallback_models
        # Primary first, then fallbacks, without duplicates.
        self.models = list(dict.fromkeys([self.model, *fallbacks]))
        self.retry_delay = retry_delay
        self.client = client
        if self.client is None and settings.GOOGLE_API_KEY:
            self.client = genai.Client(
                api_key=settings.GOOGLE_API_KEY,
                http_options=types.HttpOptions(timeout=API_TIMEOUT_SECONDS * 1000),
            )

    def is_configured(self) -> bool:
        return self.client is not None

    # ── Low-level helpers ────────────────────────────────────────────────────

    def _generate_json(self, contents: list) -> dict:
        """
        Call generate_content expecting JSON, falling back across models.

        Each model gets ATTEMPTS_PER_MODEL tries for overload/timeout errors
        (with a short backoff). A quota error, or a model that doesn't exist
        for this key, moves straight on to the next model, since each model has
        its own quota and load. Any other error (bad request) is raised at once.
        An answer that cannot be read as JSON, even after repairing small
        slips, is asked for again like an overload (smaller fallback models
        slip more often). Raises GeminiError when every model fails.
        """
        last_err: Optional[Exception] = None
        unreadable = False
        for model in self.models:
            for attempt in range(ATTEMPTS_PER_MODEL):
                try:
                    response = self.client.models.generate_content(
                        model=model,
                        contents=contents,
                        config=types.GenerateContentConfig(response_mime_type="application/json"),
                    )
                except Exception as err:
                    last_err = err
                    print(f"[Gemini] {model} attempt {attempt + 1}/{ATTEMPTS_PER_MODEL} failed: {err}")
                    if _is_quota(err) or _is_missing_model(err):
                        break                       # next model
                    if not _is_transient(err):
                        raise GeminiError(f"Gemini rejected the request: {err}") from err
                    if attempt < ATTEMPTS_PER_MODEL - 1:
                        time.sleep(self.retry_delay * (attempt + 1))
                    continue
                try:
                    result = _parse_json(response.text)
                except (json.JSONDecodeError, TypeError) as err:
                    last_err, unreadable = err, True
                    print(f"[Gemini] {model} attempt {attempt + 1}/{ATTEMPTS_PER_MODEL} gave unreadable JSON: {err}")
                    continue
                if model != self.model:
                    print(f"[Gemini] answered by fallback model {model}")
                return result

        if last_err is not None and _is_quota(last_err):
            raise GeminiError("Gemini's free quota is used up for now. Please try again later.")
        if unreadable:
            raise GeminiError("Gemini's answer could not be read, even after asking again. Please try again in a few minutes.")
        raise GeminiError("Gemini is overloaded right now. Please try again in a few minutes.")

    def _upload_file(self, path: str, mime_type: Optional[str] = None):
        """Upload a local file to the Gemini Files API and wait until it is ACTIVE."""
        config = {"mime_type": mime_type} if mime_type else None
        uploaded = self.client.files.upload(file=path, config=config)
        waited = 0
        while uploaded.state.name == "PROCESSING":
            if waited >= FILE_POLL_TIMEOUT_SECONDS:
                raise GeminiError("Timed out waiting for Gemini to process the file")
            time.sleep(FILE_POLL_SECONDS)
            waited += FILE_POLL_SECONDS
            uploaded = self.client.files.get(name=uploaded.name)
        if uploaded.state.name == "FAILED":
            raise GeminiError("Gemini could not process the uploaded file")
        return uploaded

    def _delete_file(self, uploaded) -> None:
        try:
            self.client.files.delete(name=uploaded.name)
        except Exception as err:  # Files expire after 48h anyway
            print(f"[Gemini] could not delete uploaded file {getattr(uploaded, 'name', '?')}: {err}")

    def _analyze(self, media_part, target_language: str, continuation_context: Optional[str],
                 source_language: Optional[str] = None) -> dict:
        prompt = build_analysis_prompt(target_language, continuation_context, source_language)
        result = self._generate_json([media_part, prompt])
        if not isinstance(result, dict):
            raise GeminiError("Gemini returned an unexpected response shape")
        result.setdefault("segments", [])
        if source_language:     # the creator said which language it is
            result["source_language"], result["source_language_confidence"] = source_language, 1.0
        else:
            result["source_language"] = str(result.get("source_language") or "unknown").strip().lower()
            try:
                result["source_language_confidence"] = float(result.get("source_language_confidence"))
            except (TypeError, ValueError):
                result["source_language_confidence"] = 0.0
        result["target_language"] = target_language
        return result

    # ── Public API ───────────────────────────────────────────────────────────

    def analyze_video(
        self,
        video_path: Optional[str] = None,
        video_url: Optional[str] = None,
        target_language: str = "hindi",
        continuation_context: Optional[str] = None,
        source_language: Optional[str] = None,
    ) -> dict:
        """
        Transcribe, translate and culturally adapt a video.
        Pass video_url (public URL, Gemini fetches it) or video_path (uploaded
        through the Files API, then deleted).
        """
        if not self.is_configured():
            return {"error": "Gemini API not configured. Set GOOGLE_API_KEY."}
        if not video_path and not video_url:
            return {"error": "Either video_path or video_url must be provided"}

        uploaded = None
        try:
            if video_url:
                media = types.Part.from_uri(file_uri=video_url, mime_type="video/mp4")
            else:
                uploaded = media = self._upload_file(video_path)
            return self._analyze(media, target_language, continuation_context, source_language)
        except GeminiError as err:
            return {"error": str(err)}
        except Exception as err:
            return {"error": f"Video analysis failed: {err}"}
        finally:
            if uploaded is not None:
                self._delete_file(uploaded)

    def analyze_audio(self, audio_path: str, target_language: str = "hindi",
                      source_language: Optional[str] = None) -> dict:
        """Same output as analyze_video, from an audio file (no on-screen text)."""
        if not self.is_configured():
            return {"error": "Gemini API not configured. Set GOOGLE_API_KEY."}

        ext = Path(audio_path).suffix.lower()
        mime = "audio/mp4" if ext in (".m4a", ".mp4", ".aac") else "audio/mpeg"
        uploaded = None
        try:
            uploaded = self._upload_file(audio_path, mime)
            return self._analyze(uploaded, target_language, None, source_language)
        except GeminiError as err:
            return {"error": str(err)}
        except Exception as err:
            return {"error": f"Audio analysis failed: {err}"}
        finally:
            if uploaded is not None:
                self._delete_file(uploaded)

    def shorten_lines(self, lines: List[dict], target_language: str) -> dict:
        """
        Rewrite dub lines that are too long to say in their time.
        lines: [{"id", "text", "seconds_now", "seconds_max"}].
        Returns {id: shorter_text} (only lines that came back), or {"error": ...}.
        """
        if not self.is_configured():
            return {"error": "Gemini API not configured. Set GOOGLE_API_KEY."}
        if not lines:
            return {}
        lang = language_display(target_language)
        style = _style_line(target_language)
        items = [{"id": l["id"], "text": l["text"],
                  "seconds_now": round(float(l["seconds_now"]), 1),
                  "seconds_max": round(float(l["seconds_max"]), 1)} for l in lines]
        prompt = f"""You are editing a {lang} dub script. Each line below takes "seconds_now" seconds to say at a natural pace, but the video only has "seconds_max" seconds for it.

Rewrite each line in {lang} so it can be said naturally in seconds_max seconds: shorter by roughly the same proportion. Keep the meaning, the tone, names, numbers and technical terms. Drop filler and repetition first. Do not add anything. Do not switch language.
Write {style}. Shorter everyday words are usually the easiest way to save time.

Lines:
{json.dumps(items, ensure_ascii=False)}

Respond ONLY with a JSON object: {{"lines": [{{"id": <same id>, "text": "<shorter {lang} line>"}}]}}"""
        try:
            data = self._generate_json([prompt])
        except GeminiError as err:
            return {"error": str(err)}
        # Accept ids as numbers or strings, and {"lines": [...]} or a bare list.
        wanted = {str(l["id"]): l["id"] for l in lines}
        items = data.get("lines") or data.get("segments") or [] if isinstance(data, dict) else data
        out = {}
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict):
                continue
            key = str(item.get("id", "")).strip()
            text = str(item.get("text") or item.get("translated_text") or "").strip()
            if key in wanted and text:
                out[wanted[key]] = text
        return out

    def generate_metadata(self, translated_text: str, target_language: str) -> dict:
        """YouTube title, description and tags written in the target language."""
        if not self.is_configured():
            return {"error": "Gemini API not configured. Set GOOGLE_API_KEY."}

        lang = language_display(target_language)
        prompt = f"""You are an expert YouTube SEO strategist. Below is the spoken transcript of a video localized into {lang}.
Write engaging, click-worthy YouTube metadata based strictly on this transcript. Everything must be in {lang}.

Transcript:
"{translated_text}"

Respond ONLY with a JSON object with exactly these keys:
{{
  "title": "catchy title under 70 characters",
  "description": "2-3 paragraph description that naturally includes search keywords",
  "tags": ["10 relevant tags"]
}}"""
        try:
            result = self._generate_json([prompt])
        except GeminiError as err:
            return {"error": str(err)}
        if not isinstance(result, dict) or not result.get("title"):
            return {"error": "Gemini returned incomplete metadata"}
        result["language"] = target_language
        return result

    def generate_shorts_suggestions(self, video_path: str, target_count: int = 5, video_duration_s: float = 0) -> dict:
        """
        Pick the best standalone moments for Shorts/Reels from a local video
        (uploaded through the Files API, then deleted).
        Returns {"clips": [{title, start_time_s, end_time_s, description}]} or {"error": ...}.
        """
        if not self.is_configured():
            return {"error": "Gemini API not configured. Set GOOGLE_API_KEY."}

        duration_line = (
            f"- The video is exactly {video_duration_s:.1f} seconds long. "
            f"All timestamps MUST be within 0-{video_duration_s:.1f}s.\n"
            if video_duration_s > 0 else ""
        )
        if 0 < video_duration_s < 60:
            min_clip = max(5, int(video_duration_s * 0.3))
            max_clip = int(video_duration_s * 0.9)
            clip_rule = f"- Each clip must be between {min_clip} and {max_clip} seconds long (video is short)"
        else:
            clip_rule = "- Each clip must be between 45 and 90 seconds long"

        prompt = f"""Analyze this video and identify the {target_count} best moments to extract as short-form clips (YouTube Shorts or Instagram Reels style).

Rules:
{duration_line}{clip_rule}
- Clips must not overlap
- Prioritize: key insights, surprising moments, clear standalone value, strong openings
- Avoid: intros, outros, quiet transitions, mid-sentence cuts

Return a JSON object with exactly this structure:
{{
  "clips": [
    {{
      "title": "Concise clip title (max 60 characters)",
      "start_time_s": 12.5,
      "end_time_s": 78.3,
      "description": "One sentence on why this moment works as a standalone short"
    }}
  ]
}}

Return up to {target_count} clips ordered by engagement potential (best first). If the video is too short for {target_count} non-overlapping clips, return fewer."""

        uploaded = None
        try:
            uploaded = self._upload_file(video_path)
            data = self._generate_json([uploaded, prompt])
        except GeminiError as err:
            return {"error": str(err)}
        except Exception as err:
            return {"error": f"Shorts analysis failed: {err}"}
        finally:
            if uploaded is not None:
                self._delete_file(uploaded)
        clips = data.get("clips", []) if isinstance(data, dict) else []
        return {"clips": [c for c in clips if isinstance(c, dict)]}


def _style_line(target_language: str) -> str:
    return (f"{language_style(target_language)} Keep the English words {language_display(target_language)} "
            f"speakers use every day (phone, video, channel, online, office...) written in the "
            f"{language_display(target_language)} script. No slang and no crude words")


def build_analysis_prompt(target_language: str, continuation_context: Optional[str] = None,
                          source_language: Optional[str] = None) -> str:
    """The transcreation prompt used for both video and audio analysis."""
    lang = language_display(target_language)
    style = language_style(target_language).rstrip(".")
    if source_language:
        source_note = (f"\nThe creator says this media is spoken in {source_language.title()}. "
                       f"Transcribe it as {source_language.title()}.\n")
    else:
        source_note = ("\nFirst identify the language spoken in this media. It can be English, any Indian "
                       "language, or any other language.\n")

    continuation_note = ""
    if continuation_context:
        continuation_note = (
            "\nIMPORTANT - CHUNK CONTEXT: This media is a continuation segment. "
            f'The previous chunk ended with the speaker saying: "{continuation_context}". '
            "Keep translation style, terminology and speaker identity consistent with that context.\n"
        )

    return f'''You are Nativity.ai, an expert localization agent who adapts videos for Indian audiences.
{source_note}{continuation_note}
Analyze this media comprehensively and provide a JSON response with the following structure:

{{
  "source_language": "<the language spoken, as a lowercase English name: english, hindi, tamil, spanish...>",
  "source_language_confidence": <0.0 to 1.0, how sure you are of source_language>,
  "video_metadata": {{
    "duration_seconds": <total duration>,
    "detected_speakers": <number of unique speakers>,
    "speakers": [{{"id": "<S1, S2, ...>", "gender": "<male|female>"}}],
    "content_type": "<educational|entertainment|promotional|informational>"
  }},
  "segments": [
    {{
      "id": <segment number>,
      "start_time": <seconds from the start of this media, a number with 2 decimals, e.g. 83.40>,
      "end_time": <seconds, a number with 2 decimals>,
      "speaker": "<speaker id from the speakers list, e.g. S1>",
      "speaker_gender": "<male|female>",
      "original_text": "<exact words as spoken, in the spoken language and its usual script>",
      "translated_text": "<{lang} translation>"
    }}
  ],
  "cultural_analysis": [
    {{
      "timestamp": "<MM:SS>",
      "type": "<idiom|metaphor|reference|gesture|sensitivity>",
      "context": "<what was detected in the original>",
      "adaptation": "<how it was adapted for {lang}>",
      "reasoning": "<why this adaptation was chosen, cultural insight>"
    }}
  ],
  "cultural_report": {{
    "idioms_adapted": <count>,
    "cultural_sensitivities": [
      {{
        "timestamp": "<MM:SS>",
        "description": "<what was detected>",
        "recommendation": "<suggestion for Indian audience>"
      }}
    ],
    "localization_quality_score": <1-10>,
    "notes": "<overall cultural adaptation notes>"
  }},
  "tts_instructions": {{
    "recommended_voice_gender": "<male|female|mixed>",
    "pacing_notes": "<speed adjustments needed>",
    "emotion_markers": ["<list of emotional tones detected>"]
  }}
}}

CRITICAL INSTRUCTIONS:
1. TRANSCREATE, don't just translate - adapt idioms, metaphors, and cultural references for {lang} speakers
2. Example: "Piece of cake" should become "बाएं हाथ का खेल" (left hand's game) in Hindi, NOT "Cake ka tukda"
2b. LANGUAGE STYLE (very important): write the way a popular creator who speaks {lang} talks on camera to a general audience: friendly, clear, everyday words. Use {style}. Prefer the common word over the formal, literary or textbook one. Keep the English words people use every day in {lang} (phone, video, channel, subscribe, online, office, problem...) instead of inventing rare native words for them, and write them in the {lang} script so the voice pronounces them naturally. No slang, no crude words, no street dialect, no romanized text. Only if the original speaker is clearly formal (a lecture, the news) may the {lang} be formal too.
4. Note any culturally sensitive imagery or gestures
5. Preserve technical terms when translation would lose meaning
5b. COMPLETE TRANSCRIPT (most important): include EVERY line of speech from the very start to the very end of this media, in order. Never summarize, skip or merge. One segment per sentence or short phrase, normally 2 to 8 seconds; split anything longer than 10 seconds. A talking video has a new segment every few seconds all the way through.
6. Timestamps must be accurate to a tenth of a second. Give start_time and end_time as decimal seconds from the start of this media (83.40, not "01:23"). start_time is the moment the speaker starts the line, end_time the moment they finish. The dub is placed at these exact times, so do not round to whole seconds.
6b. SPEAKERS: give each distinct person an id (S1, S2, ...) and keep it for every line they say. Set speaker_gender from how the voice sounds, so the dub uses a matching voice.
7. IMPORTANT: Populate the "cultural_analysis" array with EVERY cultural adaptation made, explaining the reasoning
8. LENGTH-MATCH FOR DUBBING: Each segment is dubbed into the window between its start_time and end_time. Keep "translated_text" close to the ORIGINAL spoken duration of that segment: concise, natural phrasing a speaker could comfortably say in that many seconds. Drop filler words and avoid padding. When {lang} would naturally be longer than the original, tighten the wording. It is better to be slightly shorter than to overflow the window.

Return ONLY valid JSON, no additional text.'''


gemini_service = GeminiService()
