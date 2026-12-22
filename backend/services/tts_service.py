"""
Text-to-speech with edge-tts (Microsoft neural voices, free).

Every line is voiced in its speaker's gender (Gemini labels both per line).
Each language has one male and one female voice, so further speakers of the
same gender get the same voice at a slightly different pitch. A line that is
too long for its slot can be voiced again shorter or slightly faster (rate),
which sounds far more natural than speeding the audio up afterwards.
"""

import asyncio
import os
from dataclasses import dataclass
from typing import List

import edge_tts

from config import LANGUAGES

TTS_RETRIES = 3          # edge-tts occasionally drops a connection
TTS_CONCURRENCY = 4      # parallel synthesis requests per job
MAX_RATE_PERCENT = 25    # a voice still sounds natural up to about 25% faster
PITCH_STEPS = ("+0Hz", "-8Hz", "+8Hz", "-15Hz", "+15Hz")  # one per speaker of the same gender


@dataclass
class AudioSegment:
    text: str
    file_path: str
    start_time: str
    end_time: str
    index: int = 0           # position in the analysis segments
    voice: str = ""
    pitch: str = "+0Hz"
    rate: int = 0            # percent faster than normal


@dataclass
class VoiceChoice:
    voice: str
    pitch: str = "+0Hz"


def get_voice(language: str, gender: str = "female") -> str:
    """Voice name for a language and gender; falls back to Hindi / female."""
    voices = LANGUAGES.get((language or "").lower(), LANGUAGES["hindi"])["voices"]
    return voices.get(gender, voices["female"])


def resolve_gender(tts_instructions: dict) -> str:
    """Gemini may answer male, female or mixed; mixed falls back to female."""
    gender = (tts_instructions or {}).get("recommended_voice_gender", "female")
    return gender if gender in ("male", "female") else "female"


def _gender(value, default: str) -> str:
    value = (value or "").strip().lower()
    return value if value in ("male", "female") else default


def assign_voices(segments: List[dict], language: str, default_gender: str = "female") -> List[VoiceChoice]:
    """
    A voice for every segment from its speaker_gender (falling back to the
    video-wide default). Speakers keep their pitch for the whole video, in
    order of first appearance within their gender.
    """
    pitches: dict = {}
    per_gender: dict = {"male": 0, "female": 0}
    choices = []
    for seg in segments:
        gender = _gender(seg.get("speaker_gender"), default_gender)
        speaker = (str(seg.get("speaker") or "").strip().lower(), gender)
        if speaker not in pitches:
            pitches[speaker] = PITCH_STEPS[per_gender[gender] % len(PITCH_STEPS)]
            per_gender[gender] += 1
        choices.append(VoiceChoice(get_voice(language, gender), pitches[speaker]))
    return choices


class TTSService:

    def __init__(self, output_dir: str):
        self.output_dir = output_dir
        os.makedirs(self.output_dir, exist_ok=True)

    async def synthesize(self, text: str, voice: str, file_path: str, rate: int = 0, pitch: str = "+0Hz") -> None:
        """Write speech for `text` to file_path (mp3). Raises after TTS_RETRIES failures."""
        last_err: Exception | None = None
        for attempt in range(TTS_RETRIES):
            try:
                await edge_tts.Communicate(text=text, voice=voice, rate=f"{rate:+d}%", pitch=pitch).save(file_path)
                if os.path.exists(file_path) and os.path.getsize(file_path) > 0:
                    return
                last_err = RuntimeError("edge-tts produced an empty file")
            except Exception as err:
                last_err = err
            await asyncio.sleep(1 + attempt)
        raise RuntimeError(f"TTS failed after {TTS_RETRIES} attempts: {last_err}")

    async def generate_segments(self, segments: List[dict], language: str, gender: str = "female") -> List[AudioSegment]:
        """
        Synthesize every segment that has translated text, in timeline order,
        each in its speaker's voice. A segment that still fails after retries
        is skipped (logged) so one bad line doesn't fail the whole job.
        """
        voices = assign_voices(segments, language, gender)
        semaphore = asyncio.Semaphore(TTS_CONCURRENCY)

        async def one(index: int, segment: dict):
            text = (segment.get("translated_text") or "").strip()
            if not text:
                return None
            path = os.path.join(self.output_dir, f"segment_{index:04d}.mp3")
            choice = voices[index]
            async with semaphore:
                try:
                    await self.synthesize(text, choice.voice, path, pitch=choice.pitch)
                except Exception as err:
                    print(f"[TTS] segment {index} skipped: {err}")
                    return None
            return AudioSegment(
                text=text,
                file_path=path,
                start_time=segment.get("start_time", "00:00"),
                end_time=segment.get("end_time", "00:00"),
                index=index,
                voice=choice.voice,
                pitch=choice.pitch,
            )

        results = await asyncio.gather(*(one(i, s) for i, s in enumerate(segments)))
        return [r for r in results if r is not None]

    async def revoice(self, clips: List[AudioSegment], texts: dict, rates: dict) -> List[AudioSegment]:
        """
        Voice some clips again: new text (texts[index]) and/or faster (rates[index]).
        The new audio is written beside the old one and only replaces it on
        success, so a failed retry keeps the line as it was. Returns the clips
        that changed.
        """
        semaphore = asyncio.Semaphore(TTS_CONCURRENCY)
        targets = [c for c in clips if c.index in texts or c.index in rates]

        async def one(clip: AudioSegment):
            text = texts.get(clip.index, clip.text)
            rate = rates.get(clip.index, clip.rate)
            temp = clip.file_path + ".retry.mp3"
            async with semaphore:
                try:
                    await self.synthesize(text, clip.voice, temp, rate=rate, pitch=clip.pitch)
                except Exception as err:
                    print(f"[TTS] segment {clip.index} kept as it was: {err}")
                    return None
            os.replace(temp, clip.file_path)
            clip.text, clip.rate = text, rate
            return clip

        results = await asyncio.gather(*(one(c) for c in targets))
        return [r for r in results if r is not None]
