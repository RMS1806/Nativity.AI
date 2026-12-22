"""
FFmpeg service: probing, cutting, and building the dubbed audio.

How a dub is built
------------------
1. plan_segments(): for every TTS clip, work out where it starts (its
   segment's start_time) and how much to speed it up (atempo) so it fits its
   time slot, capped at MAX_TEMPO.
2. build_dub_track(): place every clip at its absolute start time on one
   silent timeline. Clips are mixed in batches of MIX_BATCH_SIZE so each FFmpeg
   filter graph stays small (Render's free tier has 512 MB RAM). Intermediates
   are WAV so no AAC padding creeps into the timing.
3. stitch_video() / mix_audio_dub(): duck the original audio during speech
   (full volume in the gaps, so music and effects survive) and mix the dub
   track on top. The video stream itself is copied, not re-encoded, when the
   browser can play it as is, which keeps the creator's quality and is most
   of the CPU saved on a small server.

Every FFmpeg run that decodes video caps its threads (DECODE_THREADS):
decoder memory grows with the thread count, and FFmpeg would otherwise use
one thread per CPU the host reports, which on a container can be dozens.
"""

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from fractions import Fraction
from typing import List, Optional

MAX_TEMPO = 2.0            # never speed a line up more than 2x
MIX_BATCH_SIZE = 20        # TTS clips per FFmpeg pass
DUCK_PRE_S = 0.1           # start ducking slightly before speech
DUCK_POST_S = 0.25         # and release slightly after
TRACK_SAMPLE_RATE = 24000  # edge-tts outputs 24 kHz mono
PROCESS_TIMEOUT_S = 3600   # a stuck process is killed; a slow 0.1-CPU server needs the room
DUCK_WINDOWS_PER_FILTER = 40  # see duck_filter()
DECODE_THREADS = "2"       # see the module docstring
ANALYSIS_FPS = 1           # Gemini samples video at 1 frame a second
COPYABLE_VIDEO_CODECS = {"h264"}  # plays in every browser and on WhatsApp/YouTube as is


def parse_timestamp(value) -> float:
    """Seconds from a number or an 'SS', 'MM:SS' or 'HH:MM:SS' string (fractions allowed)."""
    if isinstance(value, (int, float)):
        return float(value)
    try:
        parts = [float(p) for p in str(value).strip().split(":")]
    except (ValueError, AttributeError):
        return 0.0
    if len(parts) == 1:
        return parts[0]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    return 0.0


def format_timestamp(seconds: float) -> str:
    """Seconds -> 'MM:SS.ss' (minutes may exceed 59), the format segments use."""
    seconds = max(0.0, seconds)
    minutes, secs = divmod(seconds, 60)
    return f"{int(minutes):02d}:{secs:05.2f}"


@dataclass
class ProcessingResult:
    success: bool
    output_path: Optional[str]
    file_size_mb: float = 0.0
    duration_seconds: float = 0.0
    error: Optional[str] = None


@dataclass
class PlannedSegment:
    file_path: str
    start_s: float
    slot_s: float      # time the original speaker took
    audio_s: float     # length of the generated TTS clip
    tempo: float       # atempo factor applied (1.0 = untouched)

    @property
    def placed_s(self) -> float:
        """Length of the clip after speed-up."""
        return self.audio_s / self.tempo if self.tempo else self.audio_s

    @property
    def overflow_s(self) -> float:
        """How far the line still runs past its slot (0 if it fits)."""
        return max(0.0, self.placed_s - self.slot_s) if self.slot_s > 0 else 0.0


def _run(cmd: List[str], timeout: int = PROCESS_TIMEOUT_S) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


class FFmpegService:

    def __init__(self):
        self.ffmpeg_available = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None

    def is_available(self) -> bool:
        return self.ffmpeg_available

    # ── Probing ──────────────────────────────────────────────────────────────

    def probe(self, source: str) -> dict:
        """
        Duration, size and codecs of a local file or URL (reads headers only).
        Returns {"error": ...} if ffprobe fails.
        """
        try:
            r = _run(["ffprobe", "-v", "error", "-print_format", "json",
                      "-show_format", "-show_streams", source], timeout=60)
        except Exception as err:
            return {"error": str(err)}
        if r.returncode != 0:
            return {"error": r.stderr.strip()[-500:] or "ffprobe failed"}
        data = json.loads(r.stdout or "{}")
        fmt = data.get("format", {})
        video = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
        audio = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
        fps = 0.0
        if video and video.get("r_frame_rate"):
            try:
                fps = float(Fraction(video["r_frame_rate"]))
            except (ValueError, ZeroDivisionError):
                fps = 0.0
        size = int(fmt.get("size", 0) or 0)
        return {
            "duration": float(fmt.get("duration", 0) or 0),
            "size_mb": size / (1024 * 1024),
            "video_codec": video.get("codec_name") if video else None,
            "audio_codec": audio.get("codec_name") if audio else None,
            "width": video.get("width") if video else None,
            "height": video.get("height") if video else None,
            "fps": fps,
        }

    def duration(self, path: str) -> float:
        info = self.probe(path)
        return 0.0 if "error" in info else info["duration"]

    # ── Extraction and cutting ───────────────────────────────────────────────

    def extract_audio(self, source: str, output_path: str, for_analysis: bool = False) -> bool:
        """
        Pull the audio track out of a video file or URL.
        for_analysis=True: 16 kHz mono (small upload for Gemini).
        for_analysis=False: 44.1 kHz stereo 160k AAC (used as the mix background).
        """
        quality = ["-ar", "16000", "-ac", "1", "-b:a", "48k"] if for_analysis else ["-ar", "44100", "-ac", "2", "-b:a", "160k"]
        r = _run(["ffmpeg", "-y", "-i", source, "-vn", "-c:a", "aac", *quality, output_path], timeout=600)
        if r.returncode != 0 or not os.path.exists(output_path):
            print(f"[FFmpeg] extract_audio failed: {r.stderr[-500:]}")
            return False
        return True

    def extract_clip(self, source: str, start_s: float, end_s: float, output_path: str) -> bool:
        """
        Cut [start_s, end_s] out of a video for a Short. Stream copy: near-instant
        and no quality loss, at the cost of starting on the keyframe at or before
        start_s (a second or two early), which is fine for a standalone clip.
        """
        duration = end_s - start_s
        if duration <= 0:
            return False
        r = _run(["ffmpeg", "-y", "-ss", f"{start_s:.3f}", "-i", source, "-t", f"{duration:.3f}",
                  "-c", "copy", "-avoid_negative_ts", "make_zero", "-movflags", "+faststart", output_path],
                 timeout=600)
        if r.returncode != 0 or not os.path.exists(output_path):
            print(f"[FFmpeg] extract_clip failed: {r.stderr[-400:]}")
            return False
        return True

    def cut_analysis_chunk(self, source: str, start_s: float, duration_s: float, output_path: str) -> bool:
        """
        Frame-exact low-resolution chunk for Gemini analysis. Gemini reads
        speech and on-screen text and samples video at 1 frame a second, so
        the chunk is 360p at ANALYSIS_FPS: encoding 30 frames a second would
        be thirty times the work for frames Gemini never looks at. Only
        keyframes are decoded (one every second or two in a normal upload),
        which cuts decoding, the bulk of the work, to about a quarter; the
        audio and every timestamp stay exact. A file whose keyframes are too
        sparse to give this chunk any picture is cut again with full decoding.
        """
        for skip in (["-skip_frame", "nokey"], []):
            r = _run(["ffmpeg", "-y", "-threads", DECODE_THREADS, *skip,
                      "-ss", f"{start_s:.3f}", "-i", source,
                      "-t", f"{duration_s:.3f}", "-vf", f"fps={ANALYSIS_FPS},scale=-2:360",
                      "-c:v", "libx264", "-preset", "ultrafast", "-crf", "30", "-threads", "1",
                      "-c:a", "aac", "-b:a", "64k", output_path])
            if r.returncode == 0 and os.path.exists(output_path) and self.probe(output_path).get("video_codec"):
                return True
        print(f"[FFmpeg] cut_analysis_chunk failed: {r.stderr[-400:]}")
        return False

    def find_silence_cut_points(self, audio_path: str, target_s: float = 240.0, min_silence_s: float = 0.5) -> list:
        """
        Split points for long media: one cut near every target_s seconds,
        snapped to the nearest silence within +/-30% so no word is cut in half.
        Returns [(start, end), ...] covering the whole file.
        """
        r = _run(["ffmpeg", "-i", audio_path, "-af", f"silencedetect=noise=-30dB:d={min_silence_s}",
                  "-f", "null", "-"])
        silence_ends = []
        for line in r.stderr.splitlines():
            if "silence_end" in line:
                try:
                    silence_ends.append(float(line.split("silence_end:")[1].split()[0]))
                except (IndexError, ValueError):
                    pass

        total = self.duration(audio_path)
        if total <= target_s:
            return [(0.0, total)]

        cuts = [0.0]
        t = target_s
        window = target_s * 0.3
        while t < total - target_s * 0.25:
            near = [s for s in silence_ends if abs(s - t) <= window]
            cuts.append(min(near, key=lambda s: abs(s - t)) if near else t)
            t += target_s
        cuts.append(total)
        return list(zip(cuts[:-1], cuts[1:]))

    # ── Dub construction ─────────────────────────────────────────────────────

    def plan_segments(self, audio_segments: List[dict]) -> List[PlannedSegment]:
        """Timing plan for every TTS clip that exists on disk, sorted by start time."""
        planned = []
        for seg in audio_segments:
            path = seg.get("file_path")
            if not path or not os.path.exists(path):
                continue
            start = parse_timestamp(seg.get("start_time", 0))
            end = parse_timestamp(seg.get("end_time", 0))
            slot = max(end - start, 0.0)
            audio = self.duration(path)
            tempo = min(audio / slot, MAX_TEMPO) if slot > 0 and audio > slot else 1.0
            planned.append(PlannedSegment(path, max(start, 0.0), slot, audio, tempo))
        planned.sort(key=lambda p: p.start_s)
        return planned

    def _mix_batch(self, batch: List[PlannedSegment], output_path: str) -> None:
        inputs, filters, labels = [], [], []
        for i, seg in enumerate(batch):
            inputs += ["-i", seg.file_path]
            delay_ms = int(round(seg.start_s * 1000))
            filters.append(
                f"[{i}:a]aresample={TRACK_SAMPLE_RATE},aformat=channel_layouts=mono,"
                f"atempo={seg.tempo:.4f},adelay={delay_ms}:all=1[t{i}]"
            )
            labels.append(f"[t{i}]")
        if len(labels) == 1:
            filters.append(f"{labels[0]}anull[out]")
        else:
            filters.append(f"{''.join(labels)}amix=inputs={len(labels)}:duration=longest:normalize=0[out]")
        r = _run(["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(filters),
                  "-map", "[out]", "-c:a", "pcm_s16le", output_path])
        if r.returncode != 0:
            raise RuntimeError(f"Dub batch mix failed: {r.stderr[-1000:]}")

    def build_dub_track(self, planned: List[PlannedSegment], output_path: str) -> None:
        """Write every planned clip onto one WAV timeline at its absolute start time."""
        if not planned:
            raise ValueError("No audio segments to mix")
        work_dir = tempfile.mkdtemp(prefix="nativity_mix_")
        try:
            batches = [planned[i:i + MIX_BATCH_SIZE] for i in range(0, len(planned), MIX_BATCH_SIZE)]
            if len(batches) == 1:
                self._mix_batch(batches[0], output_path)
                return
            batch_files = []
            for n, batch in enumerate(batches):
                path = os.path.join(work_dir, f"batch_{n:03d}.wav")
                self._mix_batch(batch, path)
                batch_files.append(path)
            inputs = [arg for path in batch_files for arg in ("-i", path)]
            labels = "".join(f"[{i}:a]" for i in range(len(batch_files)))
            r = _run(["ffmpeg", "-y", *inputs, "-filter_complex",
                      f"{labels}amix=inputs={len(batch_files)}:duration=longest:normalize=0[out]",
                      "-map", "[out]", "-c:a", "pcm_s16le", output_path])
            if r.returncode != 0:
                raise RuntimeError(f"Dub track merge failed: {r.stderr[-1000:]}")
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    @staticmethod
    def duck_filter(planned: List[PlannedSegment], background_volume: float,
                    in_label: str = "0:a", out_label: str = "bg") -> str:
        """
        Volume filters that lower the original audio only while dubbed speech plays.

        Overlapping windows are merged first, then split across chained volume
        filters of at most DUCK_WINDOWS_PER_FILTER windows each: FFmpeg's
        expression parser rejects a sum of more than about 90 terms
        ("Cannot allocate memory" on FFmpeg 7.1), which a 10-minute video
        easily reaches. The windows are disjoint, so at any moment at most
        one filter ducks and the result equals one big expression.
        """
        if not planned:
            return f"[{in_label}]anull[{out_label}]"
        windows = sorted(
            (max(0.0, p.start_s - DUCK_PRE_S), p.start_s + max(p.slot_s, p.placed_s) + DUCK_POST_S)
            for p in planned
        )
        merged = [list(windows[0])]
        for start, end in windows[1:]:
            if start <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])
        filters = []
        for i in range(0, len(merged), DUCK_WINDOWS_PER_FILTER):
            terms = "+".join(f"between(t,{start:.3f},{end:.3f})"
                             for start, end in merged[i:i + DUCK_WINDOWS_PER_FILTER])
            filters.append(f"volume='if(gt({terms},0),{background_volume},1)':eval=frame")
        return f"[{in_label}]{','.join(filters)}[{out_label}]"

    def stitch_video(
        self,
        video_path: str,
        audio_segments: List[dict],
        output_path: str,
        background_volume: float = 0.15,
    ) -> ProcessingResult:
        """
        Replace speech in a video with the dub: original audio ducked under the
        dub track. An H.264 video stream is copied untouched (full quality,
        almost no CPU); any other codec is re-encoded to 480p H.264 so the
        result plays everywhere.
        """
        if not self.ffmpeg_available:
            return ProcessingResult(False, None, error="FFmpeg not installed")
        work_dir = tempfile.mkdtemp(prefix="nativity_stitch_")
        try:
            info = self.probe(video_path)
            if "error" in info:
                raise RuntimeError(f"Cannot read video: {info['error']}")
            planned = self.plan_segments(audio_segments)
            if not planned:
                raise RuntimeError("No audio segments provided")

            track = os.path.join(work_dir, "dub.wav")
            self.build_dub_track(planned, track)

            duration = info["duration"]
            cmd = ["ffmpeg", "-y", "-i", video_path, "-i", track]
            if info["audio_codec"]:
                graph = (f"{self.duck_filter(planned, background_volume)};"
                         f"[bg][1:a]amix=inputs=2:duration=first:normalize=0[aout]")
            else:
                graph = f"[1:a]apad[aout]"
            if info.get("video_codec") in COPYABLE_VIDEO_CODECS:
                video_args = ["-c:v", "copy"]
            else:
                video_args = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "28", "-threads", "1",
                              "-vf", "scale=-2:480"]
                cmd[1:1] = ["-threads", DECODE_THREADS]
            cmd += ["-filter_complex", graph, "-map", "0:v:0", "-map", "[aout]",
                    "-t", f"{duration:.3f}", *video_args, "-movflags", "+faststart",
                    "-c:a", "aac", "-b:a", "128k", output_path]
            r = _run(cmd)
            if r.returncode != 0:
                raise RuntimeError(f"FFmpeg stitching failed: {r.stderr[-2000:]}")
            out = self.probe(output_path)
            return ProcessingResult(True, output_path, out.get("size_mb", 0), out.get("duration", 0))
        except Exception as err:
            return ProcessingResult(False, None, error=str(err))
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    def mix_audio_dub(
        self,
        original_audio_path: str,
        audio_segments: List[dict],
        output_path: str,
        background_volume: float = 0.15,
    ) -> ProcessingResult:
        """Audio-only dub: original audio ducked under the dub track, as AAC."""
        if not self.ffmpeg_available:
            return ProcessingResult(False, None, error="FFmpeg not installed")
        work_dir = tempfile.mkdtemp(prefix="nativity_audiodub_")
        try:
            planned = self.plan_segments(audio_segments)
            if not planned:
                raise RuntimeError("No audio segments provided")
            track = os.path.join(work_dir, "dub.wav")
            self.build_dub_track(planned, track)
            graph = (f"{self.duck_filter(planned, background_volume)};"
                     f"[bg][1:a]amix=inputs=2:duration=first:normalize=0[aout]")
            r = _run(["ffmpeg", "-y", "-i", original_audio_path, "-i", track,
                      "-filter_complex", graph, "-map", "[aout]",
                      "-c:a", "aac", "-b:a", "160k", output_path])
            if r.returncode != 0:
                raise RuntimeError(f"Audio dub mix failed: {r.stderr[-2000:]}")
            size_mb = os.path.getsize(output_path) / (1024 * 1024)
            return ProcessingResult(True, output_path, size_mb, self.duration(output_path))
        except Exception as err:
            return ProcessingResult(False, None, error=str(err))
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    def extract_track(self, video_path: str, output_path: str) -> bool:
        """Copy the (already dubbed) audio stream out of a video, no re-encode."""
        r = _run(["ffmpeg", "-y", "-i", video_path, "-vn", "-c:a", "copy", output_path], timeout=120)
        return r.returncode == 0 and os.path.exists(output_path)

    def create_whatsapp_version(self, input_path: str, output_path: str, target_size_mb: float = 14.5) -> ProcessingResult:
        """360p copy sized to stay under WhatsApp's 16 MB limit."""
        if not self.ffmpeg_available:
            return ProcessingResult(False, None, error="FFmpeg not installed")
        duration = self.duration(input_path) or 60.0
        audio_kbps = 64
        video_kbps = max(int(target_size_mb * 8192 / duration) - audio_kbps, 80)  # the floor only bites past ~11 min
        r = _run(["ffmpeg", "-y", "-threads", DECODE_THREADS, "-i", input_path, "-vf", "scale=-2:360",
                  "-c:v", "libx264", "-preset", "veryfast", "-threads", "1",
                  "-b:v", f"{video_kbps}k", "-maxrate", f"{video_kbps}k", "-bufsize", f"{video_kbps * 2}k",
                  "-c:a", "aac", "-b:a", f"{audio_kbps}k", "-movflags", "+faststart", output_path])
        if r.returncode != 0:
            return ProcessingResult(False, None, error=r.stderr[-1000:])
        out = self.probe(output_path)
        return ProcessingResult(True, output_path, out.get("size_mb", 0), out.get("duration", 0))


ffmpeg_service = FFmpegService()
