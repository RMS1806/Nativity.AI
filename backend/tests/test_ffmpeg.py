"""FFmpeg service: timing plan, dub track placement, stitching, cutting."""

import os

import pytest

from conftest import decoded_duration, make_tone, make_video, mean_volume, needs_ffmpeg
from services.ffmpeg_service import (MAX_TEMPO, MIX_BATCH_SIZE, FFmpegService, format_timestamp,
                                     parse_timestamp)

ff = FFmpegService()
SILENT = -60.0   # anything quieter than this counts as silence


def test_parse_timestamp_formats():
    assert parse_timestamp("00:05") == 5.0
    assert parse_timestamp("01:30.5") == 90.5
    assert parse_timestamp("1:02:03") == 3723.0
    assert parse_timestamp(12.25) == 12.25
    assert parse_timestamp("7.5") == 7.5
    assert parse_timestamp("garbage") == 0.0
    assert parse_timestamp(None) == 0.0


def test_format_timestamp_roundtrip_and_long_videos():
    assert format_timestamp(65.25) == "01:05.25"
    assert format_timestamp(3725.0) == "62:05.00"   # minutes keep counting past 59
    assert parse_timestamp(format_timestamp(1234.56)) == pytest.approx(1234.56, abs=0.01)
    assert format_timestamp(-3) == "00:00.00"


def test_duck_filter_covers_each_line_and_overflow():
    from services.ffmpeg_service import PlannedSegment
    plan = [PlannedSegment("a", 1.0, 2.0, 2.0, 1.0), PlannedSegment("b", 5.0, 1.0, 3.0, 2.0)]
    graph = FFmpegService.duck_filter(plan, 0.15)
    # first line ducks 0.9-3.25, fading down from 0.65 and back up by 3.5
    assert "(t-0.650)/0.25" in graph and "(3.500-t)/0.25" in graph
    # second line is 1.5s after the 2x cap, longer than its 1s slot: duck the whole 1.5s (4.9-6.75)
    assert "(t-4.650)/0.25" in graph and "(7.000-t)/0.25" in graph
    assert "1-0.850*(" in graph                              # down to 15%
    assert FFmpegService.duck_filter([], 0.15) == "[0:a]anull[bg]"


def test_duck_filter_stays_parseable_for_long_videos():
    """Regression: one expression with 150 windows fails on FFmpeg 7.1 (Render's image)."""
    from services.ffmpeg_service import PlannedSegment
    plan = [PlannedSegment("x", i * 6.0, 3.5, 3.0, 1.0) for i in range(150)]
    graph = FFmpegService.duck_filter(plan, 0.15)
    assert graph.count("volume=") == 4                      # 150 windows, 40 per filter
    assert all(part.count("clip(") <= 40 for part in graph.split("volume=")[1:])
    # Windows that overlap, or sit closer than two fades, merge into one.
    overlap = [PlannedSegment("x", 1.0, 2.0, 2.0, 1.0), PlannedSegment("x", 3.1, 2.0, 2.0, 1.0)]
    assert FFmpegService.duck_filter(overlap, 0.15).count("clip(") == 1
    close = [PlannedSegment("x", 1.0, 2.0, 2.0, 1.0), PlannedSegment("x", 3.6, 2.0, 2.0, 1.0)]
    assert FFmpegService.duck_filter(close, 0.15).count("clip(") == 1


@needs_ffmpeg
def test_duck_fades_down_and_back_up(tmp_path):
    """The original drops about 16.5 dB (to 15%) during speech, with a gradual fade, not a switch."""
    import subprocess
    from services.ffmpeg_service import PlannedSegment
    tone = make_tone(str(tmp_path / "bed.wav"), 6.0, freq=300)
    graph = FFmpegService.duck_filter([PlannedSegment("x", 2.1, 1.0, 1.0, 1.0)], 0.15)  # ducked 2.0-3.35
    out = str(tmp_path / "ducked.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", tone, "-filter_complex", graph, "-map", "[bg]", out], check=True)
    full = mean_volume(out, 0.2, 1.0)
    ducked = mean_volume(out, 2.2, 0.9)
    mid_fade = mean_volume(out, 1.85, 0.05)          # halfway through the 1.75-2.0 fade
    assert full - ducked == pytest.approx(16.5, abs=1.0)
    assert ducked + 2 < mid_fade < full - 2
    assert mean_volume(out, 4.0, 1.5) == pytest.approx(full, abs=0.5)   # back to full after


@needs_ffmpeg
def test_plan_segments_tempo_and_overflow(tmp_path):
    fits = make_tone(str(tmp_path / "fits.mp3"), 1.0)
    long = make_tone(str(tmp_path / "long.mp3"), 3.0)
    huge = make_tone(str(tmp_path / "huge.mp3"), 6.0)
    plan = ff.plan_segments([
        {"file_path": huge, "start_time": "00:10", "end_time": "00:12"},
        {"file_path": fits, "start_time": "00:00", "end_time": "00:02"},
        {"file_path": long, "start_time": "00:04", "end_time": "00:06"},
        {"file_path": str(tmp_path / "missing.mp3"), "start_time": "00:20", "end_time": "00:21"},
    ])
    assert [p.start_s for p in plan] == [0.0, 4.0, 10.0]           # sorted, missing file skipped
    assert plan[0].tempo == 1.0 and plan[0].overflow_s == 0.0        # short line untouched
    # 3s in a 2s slot, but the next line is at 10s: it runs 1s into the pause, no speed-up
    assert plan[1].room_s == pytest.approx(3.0) and plan[1].tempo == 1.0
    assert plan[2].tempo == MAX_TEMPO                                 # 6s into 3s of room: capped at 2x
    assert plan[2].overflow_s == pytest.approx(1.0, abs=0.1)         # 3s placed in a 2s slot


@needs_ffmpeg
def test_plan_segments_stops_before_the_next_line(tmp_path):
    long = make_tone(str(tmp_path / "long.mp3"), 3.0)
    fits = make_tone(str(tmp_path / "fits.mp3"), 1.0)
    plan = ff.plan_segments([
        {"file_path": long, "start_time": "00:04", "end_time": "00:06"},
        {"file_path": fits, "start_time": "00:06.5", "end_time": "00:07.5"},
    ])
    assert plan[0].room_s == pytest.approx(2.35)                     # up to 0.15s before the next line
    assert plan[0].tempo == pytest.approx(3.0 / 2.35, abs=0.03)


@needs_ffmpeg
def test_dub_track_places_lines_at_absolute_times(tmp_path):
    clip = make_tone(str(tmp_path / "a.mp3"), 1.0)
    plan = ff.plan_segments([
        {"file_path": clip, "start_time": "00:02", "end_time": "00:03"},
        {"file_path": clip, "start_time": "00:06", "end_time": "00:07"},
    ])
    out = str(tmp_path / "track.wav")
    ff.build_dub_track(plan, out)
    assert mean_volume(out, 0.2, 1.5) < SILENT        # nothing before the first line
    assert mean_volume(out, 2.2, 0.6) > SILENT        # first line at 2s
    assert mean_volume(out, 3.5, 2.0) < SILENT        # gap
    assert mean_volume(out, 6.2, 0.6) > SILENT        # second line at 6s


@pytest.mark.slow
@needs_ffmpeg
def test_dub_track_batches_without_cutting_lines(tmp_path):
    """Regression: the old chunked mixer trimmed lines that crossed a 90s window edge."""
    clip = make_tone(str(tmp_path / "a.mp3"), 2.0)
    segments = [{"file_path": clip, "start_time": f"00:{i * 3:02d}", "end_time": f"00:{i * 3 + 2:02d}"}
                for i in range(MIX_BATCH_SIZE + 5)]          # forces more than one batch
    segments.append({"file_path": clip, "start_time": "01:29", "end_time": "01:31"})  # crosses 90s
    out = str(tmp_path / "track.wav")
    ff.build_dub_track(ff.plan_segments(segments), out)
    assert ff.duration(out) == pytest.approx(91.0, abs=0.2)
    assert mean_volume(out, 90.2, 0.6) > SILENT        # the line keeps playing past 90s
    assert mean_volume(out, 72.2, 0.6) > SILENT        # a line from the second batch is present


@needs_ffmpeg
def test_stitch_video_keeps_duration_and_mixes_dub(tmp_path):
    video = make_video(str(tmp_path / "in.mp4"), seconds=8)
    clip = make_tone(str(tmp_path / "a.mp3"), 1.5, freq=880)
    out = str(tmp_path / "out.mp4")
    result = ff.stitch_video(video, [{"file_path": clip, "start_time": "00:03", "end_time": "00:05"}], out)
    assert result.success, result.error
    info = ff.probe(out)
    assert info["duration"] == pytest.approx(8.0, abs=0.15)
    # H.264 is copied untouched: same resolution, no re-encode.
    assert info["height"] == 360 and info["video_codec"] == "h264" and info["audio_codec"] == "aac"
    assert mean_volume(out, 3.2, 1.0) > SILENT                       # the dub is in the mix


@needs_ffmpeg
def test_dub_is_brought_to_the_originals_loudness(tmp_path):
    from tests.conftest import ffmpeg
    def tone(name, gain_db):
        path = str(tmp_path / name)
        ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:duration=4", "-af", f"volume={gain_db}dB", path)
        return path
    original = tone("orig.wav", 4)       # a normal level, inside the matching range
    dub = tone("dub.wav", -8)
    l_orig, l_dub = ff.loudness_lufs(original), ff.loudness_lufs(dub)
    assert -24 < l_orig < -14 and l_dub < l_orig - 10
    assert ff.dub_gain_db(original, dub) == pytest.approx(l_orig - l_dub, abs=0.1)
    whisper = tone("whisper.wav", -20)   # an original quieter than -24 LUFS is matched at -24
    assert ff.loudness_lufs(whisper) < -24
    assert l_dub + ff.dub_gain_db(whisper, dub) == pytest.approx(-24.0, abs=0.1)
    assert l_dub + ff.dub_gain_db(None, dub) == pytest.approx(-16.0, abs=0.1)   # no original: -16


@needs_ffmpeg
def test_stitch_video_without_original_audio(tmp_path):
    video = make_video(str(tmp_path / "silent.mp4"), seconds=5, with_audio=False)
    clip = make_tone(str(tmp_path / "a.mp3"), 1.0)
    out = str(tmp_path / "out.mp4")
    result = ff.stitch_video(video, [{"file_path": clip, "start_time": "00:01", "end_time": "00:02"}], out)
    assert result.success, result.error
    assert ff.probe(out)["duration"] == pytest.approx(5.0, abs=0.15)


@needs_ffmpeg
def test_stitch_video_reports_missing_segments(tmp_path):
    video = make_video(str(tmp_path / "in.mp4"), seconds=3)
    result = ff.stitch_video(video, [], str(tmp_path / "out.mp4"))
    assert not result.success and "No audio segments" in result.error


@needs_ffmpeg
def test_mix_audio_dub_full_quality(tmp_path):
    video = make_video(str(tmp_path / "in.mp4"), seconds=6)
    original = str(tmp_path / "orig.m4a")
    assert ff.extract_audio(video, original)
    assert ff.probe(original)["duration"] == pytest.approx(6.0, abs=0.2)
    clip = make_tone(str(tmp_path / "a.mp3"), 1.0)
    out = str(tmp_path / "dub.aac")
    result = ff.mix_audio_dub(original, [{"file_path": clip, "start_time": "00:02", "end_time": "00:03"}], out)
    assert result.success, result.error
    assert decoded_duration(out) == pytest.approx(6.0, abs=0.15)


@needs_ffmpeg
def test_extract_audio_quality_modes(tmp_path):
    import json
    import subprocess
    video = make_video(str(tmp_path / "in.mp4"), seconds=3)

    def sample_rate(path):
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                            "stream=sample_rate,channels", "-of", "json", path], capture_output=True, text=True)
        s = json.loads(r.stdout)["streams"][0]
        return int(s["sample_rate"]), s["channels"]

    small, full = str(tmp_path / "small.m4a"), str(tmp_path / "full.m4a")
    assert ff.extract_audio(video, small, for_analysis=True)
    assert ff.extract_audio(video, full)
    assert sample_rate(small) == (16000, 1)
    assert sample_rate(full) == (44100, 2)


@needs_ffmpeg
def test_analysis_chunk_cut_is_frame_exact(tmp_path):
    """Regression: stream-copy cuts start at the previous keyframe, shifting Gemini's timestamps."""
    import subprocess
    video = make_video(str(tmp_path / "in.mp4"), seconds=30, keyint=250)  # keyframe every 10s
    chunk = str(tmp_path / "chunk.mp4")
    assert ff.cut_analysis_chunk(video, 7.0, 10.0, chunk)
    r = subprocess.run(["ffprobe", "-v", "error", "-ignore_editlist", "1", "-show_entries", "format=duration",
                        "-of", "csv=p=0", chunk], capture_output=True, text=True)
    assert float(r.stdout.strip()) == pytest.approx(10.0, abs=0.15)


@needs_ffmpeg
def test_stitch_video_reencodes_codecs_browsers_cannot_play(tmp_path):
    from tests.conftest import ffmpeg
    video = str(tmp_path / "in.mp4")
    ffmpeg("-f", "lavfi", "-i", "testsrc=duration=6:size=1280x720:rate=25",
           "-f", "lavfi", "-i", "sine=frequency=110:duration=6", "-c:v", "mpeg4", "-c:a", "aac", "-shortest", video)
    clip = make_tone(str(tmp_path / "a.mp3"), 1.0)
    out = str(tmp_path / "out.mp4")
    result = ff.stitch_video(video, [{"file_path": clip, "start_time": "00:01", "end_time": "00:03"}], out)
    assert result.success, result.error
    info = ff.probe(out)
    assert info["video_codec"] == "h264" and info["height"] == 480


@needs_ffmpeg
def test_analysis_chunk_is_one_frame_a_second(tmp_path):
    import subprocess
    video = make_video(str(tmp_path / "in.mp4"), seconds=12, keyint=25)   # a keyframe every second
    chunk = str(tmp_path / "chunk.mp4")
    assert ff.cut_analysis_chunk(video, 2.0, 8.0, chunk)
    r = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0",
                        "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", chunk],
                       capture_output=True, text=True)
    assert int(r.stdout.strip()) <= 9   # 8 s at 1 fps, not 200 frames at 25 fps


@needs_ffmpeg
def test_analysis_chunk_without_a_keyframe_still_has_video(tmp_path):
    video = make_video(str(tmp_path / "in.mp4"), seconds=12, keyint=250)  # one keyframe, at 0 s
    chunk = str(tmp_path / "chunk.mp4")
    assert ff.cut_analysis_chunk(video, 2.0, 8.0, chunk)
    assert ff.probe(chunk)["video_codec"] == "h264"


@needs_ffmpeg
def test_extract_clip(tmp_path):
    video = make_video(str(tmp_path / "in.mp4"), seconds=10, keyint=25)
    clip = str(tmp_path / "clip.mp4")
    assert ff.extract_clip(video, 2.0, 6.0, clip)
    assert ff.probe(clip)["duration"] == pytest.approx(4.0, abs=1.1)
    assert not ff.extract_clip(video, 5.0, 5.0, str(tmp_path / "bad.mp4"))


@pytest.mark.slow
@needs_ffmpeg
def test_silence_cut_points_cover_whole_file(tmp_path):
    # 600s: 1s of silence every 60s, so cuts can snap to silences
    audio = str(tmp_path / "long.m4a")
    import subprocess
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    "aevalsrc='if(lt(mod(t,60),59),0.3*sin(2*PI*300*t),0)':s=16000:d=600",
                    "-c:a", "aac", audio], check=True)
    chunks = ff.find_silence_cut_points(audio, target_s=240.0)
    assert chunks[0][0] == 0.0
    assert chunks[-1][1] == pytest.approx(600.0, abs=0.5)
    assert all(a[1] == b[0] for a, b in zip(chunks, chunks[1:]))       # contiguous
    assert len(chunks) == 3
    assert chunks[1][0] == pytest.approx(240.0, abs=1.5)                # snapped to the silence end at 240s


@needs_ffmpeg
def test_short_file_is_one_chunk(tmp_path):
    audio = str(tmp_path / "short.m4a")
    make_tone(audio, 5.0)
    chunks = ff.find_silence_cut_points(audio, target_s=240.0)
    assert len(chunks) == 1 and chunks[0][1] == pytest.approx(5.0, abs=0.2)


@needs_ffmpeg
def test_whatsapp_version_is_small(tmp_path):
    video = make_video(str(tmp_path / "in.mp4"), seconds=10)
    out = str(tmp_path / "wa.mp4")
    result = ff.create_whatsapp_version(video, out, target_size_mb=1.0)
    assert result.success, result.error
    assert result.file_size_mb < 1.3
    assert ff.probe(out)["height"] == 360


@needs_ffmpeg
def test_probe_errors_are_reported(tmp_path):
    assert "error" in ff.probe(str(tmp_path / "nope.mp4"))
    assert os.path.exists(make_video(str(tmp_path / "ok.mp4"), seconds=2))
    assert ff.probe(str(tmp_path / "ok.mp4"))["fps"] == pytest.approx(25.0)
