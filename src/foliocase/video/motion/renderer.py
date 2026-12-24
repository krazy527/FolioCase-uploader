"""Picture-only motion clips for 2.5D shots: specs, cache, checks and parallel rendering.

A shot's clip is fully described by its spec: the source image hash, frame count, size, camera move, atmosphere,
seed and engine version. The clip's name is the digest of that spec, so a clip made anywhere (this job, a render
shard, an earlier run) is reused only when it would be identical, and a changed voice, shot plan or image simply
asks for a new name. Every clip is checked before use: exact frame count, size, frame rate and pixel format.
"""

from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import subprocess

from foliocase.video.motion import atmosphere as weather
from foliocase.video.motion import depth as depth_model
from foliocase.video.motion import parallax
from foliocase.video.video_style import MOTION_ENGINE_VERSION as ENGINE_VERSION

FPS = 25
SHORT_FPS = 24  # Shorts are edited at 24 frames a second
LONG_SIZE, SHORT_SIZE = (1280, 720), (720, 1280)
CRF = "20"


def motion_spec(move, image_path, scene, *, size=LONG_SIZE, vertical=False, episode_id="", extra=""):
    """The full description of one shot's clip; ``move`` comes from ``picture_moves``."""
    return {
        "engine": ENGINE_VERSION, "kind": "depth", "image_md5": depth_model.file_digest(image_path),
        "frames": int(move["frames"]), "size": list(size), "vertical": bool(vertical),
        "fps": SHORT_FPS if vertical else FPS,
        "move": {key: move.get(key) for key in ("framing", "zoom_in", "opening", "pooled", "reframe")},
        "effects": list(weather.effects_for(scene, extra)), "mood": weather.mood_of(scene),
        "seed": f"{episode_id}:{scene.get('scene_id')}",
    }


def spec_digest(spec):
    return hashlib.sha256(json.dumps(spec, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]


def clip_name(spec):
    return f"motion_{spec_digest(spec)}.mp4"


def probe(path):
    """(frames, width, height, frame rate, pixel format) of a clip, or None."""
    try:
        output = subprocess.check_output([
            "ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets",
            "-show_entries", "stream=nb_read_packets,width,height,r_frame_rate,pix_fmt", "-of", "json", str(path),
        ], text=True, timeout=60)
        stream = json.loads(output)["streams"][0]
        return (int(stream["nb_read_packets"]), stream["width"], stream["height"], stream["r_frame_rate"],
                stream["pix_fmt"])
    except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError):
        return None


def valid_clip(path, spec):
    if not Path(path).is_file():
        return False
    return probe(path) == (spec["frames"], spec["size"][0], spec["size"][1], f"{spec['fps']}/1", "yuv420p")


def render_clip(spec, image_path, out_path, cache_dir):
    """Render one clip with exactly ``spec['frames']`` frames; returns the path."""
    import cv2

    rgb = cv2.cvtColor(cv2.imread(str(image_path), cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)
    depth = depth_model.cached_depth(rgb, cache_dir, spec["image_md5"])
    size = tuple(spec["size"])
    air = weather.Atmosphere(spec["effects"], size, spec["seed"], mood=spec["mood"], fps=spec["fps"])
    temp = Path(out_path).with_suffix(".part.mp4")
    encoder = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pixel_format", "bgr24",
               "-video_size", f"{size[0]}x{size[1]}", "-framerate", str(spec["fps"]), "-i", "pipe:0",
               "-frames:v", str(spec["frames"]), "-an", "-c:v", "libx264", "-threads:v", "2", "-preset", "veryfast",
               "-crf", CRF,
               "-pix_fmt", "yuv420p", "-r", str(spec["fps"]), "-movflags", "+faststart", str(temp)]
    try:
        with subprocess.Popen(encoder, stdin=subprocess.PIPE) as process:
            try:
                for frame in parallax.render_frames(rgb, depth, spec["move"], spec["frames"], size,
                                                    vertical=spec["vertical"], atmosphere=air, fps=spec["fps"]):
                    process.stdin.write(frame.tobytes())
                process.stdin.close()
            except BrokenPipeError:
                pass
            if process.wait() != 0:
                raise subprocess.CalledProcessError(process.returncode, encoder)
    except BaseException:
        temp.unlink(missing_ok=True)  # a half-written clip must never be found later
        raise
    os.replace(temp, out_path)
    return out_path


def _render_job(job):
    spec, image_path, out_path, cache_dir = job
    try:
        if os.environ.get("FOLIOCASE_MOTION_POOL") == "1":
            import cv2

            cv2.setNumThreads(1)  # one clip per core; OpenCV's own threads would oversubscribe the runner

        render_clip(spec, image_path, out_path, cache_dir)
        return out_path, None
    except Exception as error:  # noqa: BLE001 - a failed clip falls back to the still picture
        return out_path, f"{type(error).__name__}: {error}"[:200]


def worker_count():
    requested = os.environ.get("FOLIOCASE_MOTION_WORKERS", "").strip()
    if requested.isdecimal() and int(requested) > 0:
        return int(requested)
    return max(1, min(8, os.cpu_count() or 1))


def map_depths(jobs):
    """Depth maps for every picture, made here once, so pool workers only read the cache."""
    import cv2

    errors = {}
    for spec, image_path, _, cache_dir in {(job[0]["image_md5"], job[3]): job for job in jobs}.values():
        try:
            rgb = cv2.cvtColor(cv2.imread(str(image_path), cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)
            depth_model.cached_depth(rgb, cache_dir, spec["image_md5"])
        except Exception as error:  # noqa: BLE001 - every clip of this picture keeps the still image
            errors[spec["image_md5"]] = f"depth map failed ({type(error).__name__})"
    return errors


def render_many(jobs, workers=None):
    """Render (spec, image path, out path, cache dir) jobs in parallel; returns {out path: error or None}.

    Workers are spawned, never forked: a fork after OpenCV or ONNX Runtime started their threads can deadlock.
    """
    jobs = list(jobs)
    if not jobs:
        return {}
    workers = min(len(jobs), workers or worker_count())
    if workers == 1:
        return dict(map(_render_job, jobs))
    failed = map_depths(jobs)
    results = {job[2]: failed[job[0]["image_md5"]] for job in jobs if job[0]["image_md5"] in failed}
    jobs = [job for job in jobs if job[2] not in results]
    previous = os.environ.get("FOLIOCASE_MOTION_POOL")
    os.environ["FOLIOCASE_MOTION_POOL"] = "1"
    try:
        with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("spawn")) as pool:
            return {**results, **dict(pool.map(_render_job, jobs))}
    except (BrokenProcessPool, OSError) as error:
        # A worker that cannot start or dies takes the pool with it; finish the clips in this process.
        print(f"[Warn] 2.5D render pool stopped ({type(error).__name__}). Rendering the clips one by one.", flush=True)
        finished = {job[2]: None for job in jobs if valid_clip(job[2], job[0])}
        return {**results, **finished, **dict(map(_render_job, [job for job in jobs if job[2] not in finished]))}
    finally:
        if previous is None:
            os.environ.pop("FOLIOCASE_MOTION_POOL", None)
        else:
            os.environ["FOLIOCASE_MOTION_POOL"] = previous


@dataclass
class MotionRenderer:
    """Gives render_long and render_short a checked clip per 2.5D shot, or None for the still-image path.

    ``store`` (optional) fetches clips made earlier, for example by render shards, with ``fetch(name, path)``.
    In ``plan_only`` mode nothing is rendered: specs are collected so they can be rendered in parallel first.
    """

    work_dir: Path
    episode_id: str = ""
    store: object = None
    plan_only: bool = False
    planned: list = field(default_factory=list)
    modes: dict = field(default_factory=dict)
    fallbacks: dict = field(default_factory=dict)
    shot_modes: dict = field(default_factory=dict)
    from_store: int = 0

    def __post_init__(self):
        self.work_dir = Path(self.work_dir)
        self.clip_dir = self.work_dir / "motion"
        self.cache_dir = self.work_dir / "motion_cache"
        self.clip_dir.mkdir(parents=True, exist_ok=True)

    def spec(self, move, image_path, scene, *, vertical=False):
        return motion_spec(move, image_path, scene, size=SHORT_SIZE if vertical else LONG_SIZE, vertical=vertical,
                           episode_id=self.episode_id)

    def scene_clips(self, scene, pictures, moves, *, skip=(), vertical=False, prefix=""):
        """One entry per picture: its clip, or None for a card, a local fallback card or a failed render."""
        clips = []
        for (shot, asset, _), move in zip(pictures, moves, strict=True):
            if move is None or Path(asset).name in skip:
                clips.append(None)
                continue
            label = f"{prefix}s{int(scene['scene_id']):03d}_sh{shot.number:02d}"
            clips.append(self.clip(move, asset, scene, vertical=vertical, label=label))
        return clips

    def clip(self, move, image_path, scene, *, vertical=False, label=""):
        """A checked clip for this shot, or None (the caller then uses the still-image filter)."""
        try:
            spec = self.spec(move, image_path, scene, vertical=vertical)
        except OSError as error:
            return self._fallback(label, f"source image unreadable ({type(error).__name__})")
        path = self.clip_dir / clip_name(spec)
        if valid_clip(path, spec):
            return self._used(path, label)
        if self.store is not None:
            try:
                if self.store.fetch(path.name, path) and valid_clip(path, spec):
                    self.from_store += 1
                    return self._used(path, label)
            except Exception as error:  # noqa: BLE001 - a store problem only means rendering here
                print(f"[Warn] Motion clip {path.name} unavailable from the store ({type(error).__name__}).", flush=True)
            path.unlink(missing_ok=True)
        if self.plan_only:
            self.planned.append({"spec": spec, "image": str(image_path), "name": path.name})
            return None
        _, error = _render_job((spec, image_path, path, self.cache_dir))
        if error or not valid_clip(path, spec):
            return self._fallback(label, f"depth render failed ({error or 'clip check failed'})")
        return self._used(path, label)

    def prerender(self, workers=None):
        """Render every planned clip in parallel; later ``clip`` calls find them in place."""
        unique = {row["name"]: row for row in self.planned}  # a repeated shot is one clip
        jobs = [(row["spec"], row["image"], self.clip_dir / row["name"], self.cache_dir) for row in unique.values()]
        results = render_many(jobs, workers)
        failed = {Path(path).name: error for path, error in results.items() if error}
        for name, error in failed.items():
            print(f"[Warn] Motion clip {name} failed: {error}", flush=True)
        return len(jobs) - len(failed), failed

    def _used(self, path, label):
        self.modes["depth"] = self.modes.get("depth", 0) + 1
        if label:
            self.shot_modes[label] = "depth"
        return path

    def _fallback(self, label, reason):
        self.modes["image"] = self.modes.get("image", 0) + 1
        label = label or f"shot {sum(self.modes.values())}"
        self.fallbacks[label] = reason
        self.shot_modes[label] = "image"
        return None

    def report(self, style):
        return {"style": style, "modes": dict(sorted(self.modes.items())), "clips_from_shards": self.from_store,
                **({"fallbacks": self.fallbacks} if self.fallbacks else {})}
