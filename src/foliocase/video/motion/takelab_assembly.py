"""Conform, join and verify private TakeLab picture and muxed audio."""

import json
from pathlib import Path
import re
import subprocess

from PIL import Image, ImageDraw, ImageFont, features

from foliocase.audio import mastering
from foliocase.trials.takelab import FPS, SAMPLE_RATE, SAMPLES_PER_FRAME
from foliocase.video.motion.takelab_media import SIZE, run_ffmpeg


VIDEO_CLOCK = 24_000
FRAME_TICKS = VIDEO_CLOCK // FPS
AAC_BITRATE = "320k"
VIDEO_ENCODE = ("-c:v", "libx264", "-preset", "veryfast", "-threads", "2", "-crf", "17", "-pix_fmt", "yuv420p")
STREAM_FORMAT = ("codec_name", "codec_type", "profile", "level", "width", "height", "pix_fmt", "sample_aspect_ratio",
                 "field_order", "color_range", "color_space", "color_transfer", "color_primaries", "chroma_location",
                 "is_avc", "nal_length_size", "extradata_hash")


def ffmpeg(*args, level="error"):
    try:
        return run_ffmpeg(*args, level=level, timeout=900).stderr.decode(errors="replace")
    except subprocess.CalledProcessError as error:
        raise ValueError(f"FFmpeg assembly failed. {error.stderr.decode(errors='replace').strip()}") from error


def probe(path, *args):
    return json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe",
                                              *args, "-of", "json", str(path)], timeout=600))


def video_stream(path, *, count=False):
    extra = ["-count_frames"] if count else []
    rows = probe(path, "-select_streams", "v:0", "-show_streams", "-show_data_hash", "sha256", *extra)["streams"]
    if len(rows) != 1:
        raise ValueError(f"Expected a video stream in {path.name}.")
    return rows[0]


def locked_video(path, frames, *, count=False):
    stream = video_stream(path, count=count)
    expected = {"codec_name": "h264", "width": SIZE[0], "height": SIZE[1], "pix_fmt": "yuv420p",
                "time_base": f"1/{VIDEO_CLOCK}", "avg_frame_rate": f"{FPS}/1", "start_pts": 0,
                "duration_ts": frames * FRAME_TICKS}
    if count:
        expected["nb_read_frames"] = str(frames)
    if any(stream.get(key) != value for key, value in expected.items()):
        raise ValueError(f"{path.name} does not match the locked picture format or duration.")
    if stream.get("color_transfer") in {"smpte2084", "arib-std-b67"}:
        raise ValueError(f"{path.name} needs a reviewed SDR conversion before assembly.")
    return stream


def video_packets(path, frames):
    packets = probe(path, "-select_streams", "v:0", "-show_packets", "-show_data_hash", "sha256",
                    "-show_entries", "packet=pts,dts,duration,data_hash")["packets"]
    if (len(packets) != frames or sorted(row["pts"] for row in packets) != list(range(0, frames * FRAME_TICKS, FRAME_TICKS))
            or any(row["duration"] != FRAME_TICKS for row in packets)
            or any(left["dts"] >= right["dts"] for left, right in zip(packets, packets[1:]))):
        raise ValueError(f"{path.name} has invalid frame timestamps or discontinuous decode order.")
    return [row["data_hash"] for row in packets]


def verify_aac_packets(path, samples):
    rows = probe(path, "-select_streams", "a:0", "-show_packets",
                 "-show_entries", "packet=pts,dts,duration:packet_side_data=skip_samples,discard_padding")["packets"]
    if not rows:
        raise ValueError("The final AAC stream has no packets.")
    priming = sum(item.get("skip_samples", 0) for item in rows[0].get("side_data_list", []))
    padding = sum(item.get("discard_padding", 0) for item in rows[-1].get("side_data_list", []))
    if (rows[0]["pts"] + priming != 0 or rows[-1]["pts"] + rows[-1]["duration"] - padding != samples
            or any(row["dts"] != row["pts"] or row["duration"] <= 0 for row in rows)
            or any(left["pts"] + left["duration"] != right["pts"] for left, right in zip(rows, rows[1:]))):
        raise ValueError("AAC priming or packet timestamps disagree with the picture clock.")


def render_title(path, text, font_path, *, hindi):
    if hindi and not features.check_feature("raqm"):
        raise ValueError("Hindi overlay titles need Pillow with libraqm shaping support.")
    image = Image.new("RGBA", (1550, 128))
    draw = ImageDraw.Draw(image)
    layout = ImageFont.Layout.RAQM if hindi else ImageFont.Layout.BASIC
    for size in range(66, 29, -2):
        font = ImageFont.truetype(str(font_path), size, layout_engine=layout)
        left, top, right, bottom = draw.textbbox((0, 0), text, font=font, anchor="mm", stroke_width=2)
        if max(abs(left), abs(right)) <= 750 and max(abs(top), abs(bottom)) <= 60:
            break
    else:
        raise ValueError("The title does not fit the picture safe area at a readable size.")
    draw.text((775, 64), text, font=font, anchor="mm", fill="#fff5e6", stroke_width=2, stroke_fill="#20180f")
    image.save(path)


def conform_segment(source, target, *, start=0, end=None, title=None):
    width, height = SIZE
    filters = "setpts=PTS-STARTPTS"
    if end is not None:
        filters = f"trim=start_frame={start}:end_frame={end},{filters}"
    filters += (f",fps={FPS},scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p")
    args = ["-xerror", "-protocol_whitelist", "file,pipe", "-i", source]
    if title:
        png, first, last = title
        fade = min(6, (last - first) // 4)
        overlay = "[1:v]format=rgba"
        if fade >= 2:
            overlay += f",fade=t=in:s={first}:n={fade}:alpha=1,fade=t=out:s={last - fade}:n={fade}:alpha=1"
        graph = (f"[0:v]{filters}[base];{overlay}[title];"
                 f"[base][title]overlay=x=(W-w)/2:y=H*0.115:shortest=1:enable='between(n,{first},{last - 1})'[v]")
        args += ["-loop", "1", "-framerate", FPS, "-i", png, "-filter_complex_threads", "2", "-filter_complex", graph, "-map", "[v]"]
    else:
        args += ["-map", "0:v:0", "-vf", filters]
    ffmpeg(*args, "-an", *VIDEO_ENCODE, "-video_track_timescale", VIDEO_CLOCK, "-map_metadata", "-1", target)
    return end - start if end is not None else int(video_stream(target, count=True)["nb_read_frames"])


def concat_list(path, segments):
    lines = ["ffconcat version 1.0"]
    total = 0
    for source, count in segments:
        name = Path(source).as_posix()
        if "\r" in name or "\n" in name:
            raise ValueError("Picture filenames cannot contain a line break.")
        name = name.replace("'", "'\\''")
        start = round(total * 1_000_000 / FPS)
        total += count
        end = round(total * 1_000_000 / FPS)
        lines += [f"file '{name}'", f"duration {(end - start) / 1_000_000:.6f}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def sdr_filter(stream):
    fields = {"ispace": "color_space", "iprimaries": "color_primaries", "itrc": "color_transfer"}
    source = {option: stream.get(field, "bt709") for option, field in fields.items()}
    source = {option: "bt709" if value in {"unknown", "unspecified"} else value for option, value in source.items()}
    source["irange"] = "jpeg" if stream.get("color_range") == "pc" else "mpeg"
    settings = ":".join(f"{key}={value}" for key, value in source.items())
    return f"colorspace=all=bt709:range=mpeg:{settings},setsar=1"


def join_picture(segments, target, scratch):
    frames = sum(count for _, count in segments)
    sources = [locked_video(path, count) for path, count in segments]
    specs = {tuple(stream.get(key) for key in STREAM_FORMAT) for stream in sources}
    reason = "incompatible_segment_headers"
    if len(specs) == 1 and next(iter(specs))[-1]:
        listing = scratch / "picture.ffconcat"
        concat_list(listing, segments)
        print(f"[TakeLab] Joining {len(segments)} compatible picture segments by stream copy.", flush=True)
        try:
            ffmpeg("-xerror", "-f", "concat", "-safe", "0", "-auto_convert", "0", "-i", listing,
                   "-map", "0:v:0", "-an", "-c:v", "copy", "-video_track_timescale", VIDEO_CLOCK, target)
            locked_video(target, frames)
            hashes = [digest for path, count in segments for digest in video_packets(path, count)]
            if video_packets(target, frames) != hashes:
                raise ValueError("Video packet data changed during concat.")
            return {"method": "stream_copy", "frames": frames}
        except ValueError:
            reason = "copy_validation_failed"
    inputs = [arg for path, _ in segments for arg in ("-i", path)]
    print(f"[TakeLab] Normalizing {len(segments)} picture segments before joining ({reason}).", flush=True)
    parts = [f"[{index}:v]{sdr_filter(stream)}[seg{index}]" for index, stream in enumerate(sources)]
    joined = "".join(f"[seg{index}]" for index in range(len(sources)))
    parts.append(f"{joined}concat=n={len(segments)}:v=1:a=0,setpts=N/({FPS}*TB),format=yuv420p[v]")
    graph = ";".join(parts)
    ffmpeg("-xerror", *inputs, "-filter_complex_threads", "2", "-filter_complex", graph, "-map", "[v]", "-an",
           *VIDEO_ENCODE, "-bf", "0", "-r", FPS, "-video_track_timescale", VIDEO_CLOCK, target)
    locked_video(target, frames)
    video_packets(target, frames)
    return {"method": "normalized_join", "reason": reason, "frames": frames}


def append_outro_audio(scene, video, explicit_audio, target, frames):
    count = frames * SAMPLES_PER_FRAME
    source = explicit_audio or video
    has_audio = probe(source, "-select_streams", "a:0", "-show_entries", "stream=index").get("streams")
    if not has_audio and explicit_audio:
        raise ValueError("The selected outro audio file has no audio stream.")
    aligned = f"aresample={SAMPLE_RATE},aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS"
    if has_audio:
        tail = target.with_name("outro-audio.wav")
        ffmpeg("-protocol_whitelist", "file,pipe", "-i", source, "-map", "0:a:0", "-af", aligned +
               f",atrim=end_sample={count + SAMPLES_PER_FRAME + 1}", "-c:a", "pcm_f32le", tail)
        stream, = probe(tail, "-select_streams", "a:0", "-show_entries", "stream=duration_ts")["streams"]
        if abs(stream["duration_ts"] - count) > SAMPLES_PER_FRAME:
            raise ValueError("Outro audio and picture differ by more than one frame.")
        inputs = ["-i", tail]
    else:
        inputs = ["-f", "lavfi", "-i", f"anullsrc=r={SAMPLE_RATE}:cl=stereo"]
    graph = f"[1:a]apad=whole_len={count},atrim=end_sample={count}[tail];[0:a][tail]concat=n=2:v=0:a=1[a]"
    ffmpeg("-i", scene, *inputs, "-filter_complex", graph, "-map", "[a]", "-ar", SAMPLE_RATE,
           "-c:a", "pcm_f32le", target)


def mux_master(picture, premaster, target, frames, target_lufs):
    count = frames * SAMPLES_PER_FRAME
    source_lufs, source_peak = mastering.measure(premaster)
    if count < .4 * SAMPLE_RATE or source_lufs < mastering.SILENT_LUFS:
        raise ValueError("The full cut needs measurable audio for the encoded loudness gate.")
    ceiling = mastering.LIMITER_CEILING_DB
    for renders in range(1, mastering.MAX_RENDERS + 1):
        gain = mastering.fit_gain(premaster, source_lufs, ceiling, target_lufs=target_lufs, sample_rate=SAMPLE_RATE)
        chain = mastering.master_filter(gain, ceiling, sample_rate=SAMPLE_RATE)
        chain += f",apad=whole_len={count},atrim=end_sample={count}"
        ffmpeg("-xerror", "-i", picture, "-i", premaster, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
               "-af", chain, "-c:a", "aac", "-b:a", AAC_BITRATE, "-video_track_timescale", VIDEO_CLOCK,
               "-movie_timescale", SAMPLE_RATE, "-movflags", "+faststart", "-map_metadata", "-1", target)
        loudness, peak = mastering.measure(target)
        if peak <= mastering.TRUE_PEAK_CEILING:
            break
        ceiling = max(mastering.LOWEST_CEILING_DB, ceiling - (peak - mastering.TRUE_PEAK_CEILING) - .3)
    low, high = (-15.0, -13.0) if target_lufs == -14 else mastering.LOUDNESS_WINDOW
    if not low <= loudness <= high or peak > mastering.TRUE_PEAK_CEILING:
        raise ValueError(f"Encoded audio failed QC at {loudness:.1f} LUFS and {peak:.1f} dBTP.")
    streams = probe(target, "-show_entries", "stream=codec_type,codec_name,start_pts,sample_rate,channels,time_base,duration_ts")
    expected = {"codec_type": "audio", "codec_name": "aac", "sample_rate": str(SAMPLE_RATE), "channels": 2,
                "time_base": f"1/{SAMPLE_RATE}", "start_pts": 0, "duration_ts": count}
    if len(streams["streams"]) != 2 or streams["streams"][1] != expected:
        raise ValueError("The muxed audio stream is not exact-length zero-start stereo AAC.")
    verify_aac_packets(target, count)
    locked_video(target, frames, count=True)
    if video_packets(target, frames) != video_packets(picture, frames):
        raise ValueError("The mux changed picture packets.")
    return {"sample_rate": SAMPLE_RATE, "samples": count, "target_lufs": target_lufs, "input_lufs": source_lufs,
            "input_true_peak_dbtp": source_peak, "encoded_lufs": loudness, "encoded_true_peak_dbtp": peak,
            "bitrate": AAC_BITRATE, "gain_db": round(gain, 2), "renders": renders, "av_end_delta_samples": 0}


def black_intervals(path, allowed):
    log = ffmpeg("-xerror", "-i", path, "-map", "0:v:0", "-an", "-vf", "blackframe=amount=98:threshold=24",
                 "-f", "null", "-", level="info")
    intervals = []
    for index in map(int, re.findall(r"frame:(\d+) pblack:", log)):
        if not any(first <= index < last for first, last in allowed):
            raise ValueError(f"Unplanned black interval at frame {index}.")
        if intervals and intervals[-1]["end_frame"] == index:
            intervals[-1]["end_frame"] += 1
        else:
            intervals.append({"start_frame": index, "end_frame": index + 1})
    return intervals
