"""Check and conform private TakeLab video and Foley deliverables."""

import json
import re
import subprocess
import wave

from foliocase.trials.takelab import FPS, SAMPLE_RATE, SAMPLES_PER_FRAME, pcm_samples


SIZE = (1920, 1080)
TAIL_FRAMES = 10
CLOCK = f"setpts=PTS-STARTPTS,fps={FPS}:round=up"


class RejectedPicture(ValueError):
    """A completed render failed picture validation. The model server can stay warm."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def run_ffmpeg(*args, level="error", timeout=180):
    return subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-v", level, "-y", *map(str, args)],
                          capture_output=True, check=True, timeout=timeout)


def streams(path, *, count=False):
    more = ["-count_frames"] if count else []
    fields = "stream=codec_type,codec_name,width,height,pix_fmt,avg_frame_rate,time_base,nb_read_frames"
    data = subprocess.check_output(["ffprobe", "-v", "error", *more, "-show_entries", fields,
                                    "-of", "json", str(path)], timeout=60)
    return json.loads(data)["streams"]


def dialogue_slice(source, target, shot):
    start, end = (shot[field] * SAMPLES_PER_FRAME for field in ("start_frame", "end_frame"))
    speech = shot["speech"]
    left, right = (speech[field] * SAMPLES_PER_FRAME for field in ("start_frame", "end_frame"))
    if pcm_samples(source) < end:
        raise ValueError("The bundle voice track ends before the dialogue shot.")
    with wave.open(str(source), "rb") as reader:
        reader.setpos(start + left)
        spoken = reader.readframes(right - left)
    if len(spoken) != (right - left) * 4 or not any(spoken):
        raise ValueError("The selected dialogue interval needs audible dry speech.")
    with wave.open(str(target), "wb") as writer:
        writer.setparams((2, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
        writer.writeframes(bytes(left * 4) + spoken + bytes((end - start - right) * 4))


def conform_video(source, target, frames, *, animate, allow_hold, portrait=False, tolerate_freeze=False,
                  end_guided_frames=None):
    """Conform a delivered clip to the locked picture spec. ``tolerate_freeze`` reports a still interval instead of
    failing, so the reviewer can tell a natural pause from a frozen shot."""
    video = next((stream for stream in streams(source, **({"count": True} if end_guided_frames else {}))
                  if stream["codec_type"] == "video"), None)
    if portrait and (not video or not .50 <= video["width"] / video["height"] <= .63):
        raise RejectedPicture("framing", "The configured portrait graph must deliver a portrait video stream.")
    if not portrait and (not video or not 1.6 <= video["width"] / video["height"] <= 2.0):
        raise RejectedPicture("framing", "A motion take needs a landscape video stream close to 16:9.")
    minimum = frames + TAIL_FRAMES if animate and not end_guided_frames else frames
    clock = CLOCK
    if end_guided_frames:
        if frames < 2 or end_guided_frames < 2 or video.get("nb_read_frames") != str(end_guided_frames):
            raise RejectedPicture("duration", "The guided picture did not deliver its exact first-to-last frame span.")
        # Put the actual last decoded frame on the final delivery tick; keep it visible to the FPS filter at EOF.
        clock = ("tpad=stop_mode=clone:stop=1,settb=1/2400000,"
                 f"setpts=N*100000*{frames - 1}/{end_guided_frames - 1},fps={FPS}:round=near")
    counted = run_ffmpeg("-xerror", "-i", source, "-map", "0:v:0", "-an", "-vf", clock + ",scale=160:90",
                         "-frames:v", minimum, "-f", "framehash", "-").stdout
    if sum(line[:1].isdigit() for line in counted.splitlines()) != minimum:
        raise RejectedPicture("duration", f"Motion output is too short. It must cover {minimum} frames on the {FPS} fps clock.")
    width, height = SIZE
    filters = (f"{clock},scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,"
               f"crop={width}:{height},setsar=1")
    if portrait:
        filters = (f"{clock},scale=608:1080:force_original_aspect_ratio=increase:flags=lanczos,"
                   f"crop=608:1080,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1")
    run_ffmpeg("-xerror", "-i", source, "-map", "0:v:0", "-an", "-vf", filters, "-frames:v", frames,
               "-c:v", "libx264", "-preset", "veryfast", "-threads", 2, "-crf", 17, "-pix_fmt", "yuv420p",
               "-video_track_timescale", 24_000, "-map_metadata", -1, target)
    expected = {"codec_type": "video", "codec_name": "h264", "width": width, "height": height,
                "pix_fmt": "yuv420p", "avg_frame_rate": f"{FPS}/1", "time_base": "1/24000",
                "nb_read_frames": str(frames)}
    if streams(target, count=True) != [expected]:
        raise RejectedPicture("format", "Conformed picture does not match its locked frame count and stream format.")
    filters = (("crop=608:1080," if portrait else "") + "blackdetect=d=0.25:pix_th=0.05,freezedetect=n=-50dB:d=0.8")
    report = run_ffmpeg("-xerror", "-i", target, "-map", "0:v:0", "-vf", filters, "-f", "null", "-",
                        level="info").stderr.decode(errors="replace")
    if "black_start:" in report:
        raise RejectedPicture("black", "A black interval was detected in the delivered picture.")
    frozen = "freeze_start:" in report
    # A pause can be reviewed in a story clip. A freeze from the first frame to the end has no action to review.
    starts = [float(value) for value in re.findall(r"freeze_start:\s*([\d.]+)", report)]
    ends = [float(value) for value in re.findall(r"freeze_end:\s*([\d.]+)", report)]
    frozen_throughout = bool(starts and starts[0] <= 1 / FPS and (not ends or ends[0] >= (frames - 1) / FPS))
    if frozen and not allow_hold and (not tolerate_freeze or frozen_throughout):
        raise RejectedPicture("freeze", "An unexpected freeze was detected in the delivered picture.")
    return {"frames": frames, "fps": FPS, "size": list(SIZE), "time_base": "1/24000",
            "minimum_source_frames_checked": minimum, "freeze_detected": frozen}


def review_frames(video, folder, frames):
    positions = sorted({0, frames // 2, frames - 1})
    expression = "+".join(fr"eq(n\,{position})" for position in positions)
    run_ffmpeg("-xerror", "-i", video, "-map", "0:v:0", "-vf", "select=" + expression,
               "-frames:v", len(positions), "-fps_mode", "passthrough", "-threads", 1, folder / "review_%02d.png")
    names = [f"review_{index:02d}.png" for index in range(1, len(positions) + 1)]
    if not all((folder / name).is_file() for name in names):
        raise ValueError("Could not extract the continuity review frames.")
    return dict(zip(names, positions, strict=True))


def conform_foley(source, target, frames, scratch):
    samples = frames * SAMPLES_PER_FRAME
    normalized = scratch / "normalized.wav"
    filters = f"aresample={SAMPLE_RATE},aformat=channel_layouts=stereo,atrim=end_sample={samples}"
    run_ffmpeg("-xerror", "-i", source, "-map", "0:a:0", "-vn", "-c:a", "pcm_s16le", "-af", filters, normalized)
    length = pcm_samples(normalized)
    if length < max(1, samples - SAMPLES_PER_FRAME):
        raise ValueError("Foley output is more than one frame shorter than the accepted picture.")
    with wave.open(str(normalized), "rb") as reader:
        raw = reader.readframes(length)
    if len(raw) != length * 4 or not any(raw):
        raise ValueError("Foley has no audible samples in this shot.")
    with wave.open(str(target), "wb") as writer:
        writer.setparams((2, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
        writer.writeframes(raw + bytes((samples - length) * 4))
    return {"sample_rate": SAMPLE_RATE, "samples": samples, "channels": 2, "padded_samples": samples - length}
