"""
Text-to-speech with edge-tts (Microsoft neural voices, free).
"""

import asyncio
import os
from dataclasses import dataclass
from typing import List

import edge_tts

from config import LANGUAGES

TTS_RETRIES = 3          # edge-tts occasionally drops a connection
TTS_CONCURRENCY = 4      # parallel synthesis requests per job


@dataclass
class AudioSegment:
    text: str
    file_path: str
    start_time: str
    end_time: str


def get_voice(language: str, gender: str = "female") -> str:
    """Voice name for a language and gender; falls back to Hindi / female."""
    voices = LANGUAGES.get((language or "").lower(), LANGUAGES["hindi"])["voices"]
    return voices.get(gender, voices["female"])


def resolve_gender(tts_instructions: dict) -> str:
    """Gemini may answer male, female or mixed; mixed falls back to female."""
    gender = (tts_instructions or {}).get("recommended_voice_gender", "female")
    return gender if gender in ("male", "female") else "female"


class TTSService:

    def __init__(self, output_dir: str):
        self.output_dir = output_dir
        os.makedirs(self.output_dir, exist_ok=True)

    async def synthesize(self, text: str, voice: str, file_path: str) -> None:
        """Write speech for `text` to file_path (mp3). Raises after TTS_RETRIES failures."""
        last_err: Exception | None = None
        for attempt in range(TTS_RETRIES):
            try:
                await edge_tts.Communicate(text=text, voice=voice).save(file_path)
                if os.path.exists(file_path) and os.path.getsize(file_path) > 0:
                    return
                last_err = RuntimeError("edge-tts produced an empty file")
            except Exception as err:
                last_err = err
            await asyncio.sleep(1 + attempt)
        raise RuntimeError(f"TTS failed after {TTS_RETRIES} attempts: {last_err}")

    async def generate_segments(self, segments: List[dict], language: str, gender: str = "female") -> List[AudioSegment]:
        """
        Synthesize every segment that has translated text, in timeline order.
        A segment that still fails after retries is skipped (logged) so one bad
        line doesn't fail the whole job.
        """
        voice = get_voice(language, gender)
        semaphore = asyncio.Semaphore(TTS_CONCURRENCY)

        async def one(index: int, segment: dict):
            text = (segment.get("translated_text") or "").strip()
            if not text:
                return None
            path = os.path.join(self.output_dir, f"segment_{index:04d}.mp3")
            async with semaphore:
                try:
                    await self.synthesize(text, voice, path)
                except Exception as err:
                    print(f"[TTS] segment {index} skipped: {err}")
                    return None
            return AudioSegment(
                text=text,
                file_path=path,
                start_time=segment.get("start_time", "00:00"),
                end_time=segment.get("end_time", "00:00"),
            )

        results = await asyncio.gather(*(one(i, s) for i, s in enumerate(segments)))
        return [r for r in results if r is not None]
