"""Run TakeLab shots on a Modal worker that reuses its ComfyUI process."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

import modal
import requests

from foliocase.trials import takelab, takelab_cloud as cloud, takelab_keyframes as keys, takelab_motion as motion
from foliocase.video.media_tools import require_media_tools
from foliocase.video.motion.takelab_media import RejectedPicture


IMAGE = os.getenv("TAKELAB_COMFY_IMAGE", "")
VOLUME = os.getenv("TAKELAB_MODAL_VOLUME", "")
CONFIG_MOUNT = "/takelab-config"
PROFILES_MOUNT = "/opt/foliocase-motion-profiles"
CONFIG = Path(CONFIG_MOUNT)
BUILTIN_PROFILES = Path(PROFILES_MOUNT)
COMFY = os.getenv("TAKELAB_COMFY_ENTRY", "/opt/ComfyUI/main.py")
app = modal.App("foliocase-takelab-pilot")


def transfer(source, target):
    try:
        with requests.get(source, stream=True, timeout=(15, 120)) as response:
            if response.status_code != 200:
                raise ValueError(f"R2 input download failed with HTTP {response.status_code}.")
            received = 0
            with target.open("xb") as output:
                for chunk in response.iter_content(chunk_size=1024**2):
                    received += len(chunk)
                    if received > cloud.MAX_ARCHIVE:
                        raise ValueError("R2 input exceeds the hosted scene limit.")
                    output.write(chunk)
    except requests.RequestException:
        raise RuntimeError("The worker could not download the signed R2 input.") from None


def wait_ready(process):
    deadline = time.monotonic() + 180
    while process.poll() is None and time.monotonic() < deadline:
        try:
            if requests.get("http://127.0.0.1:8188/system_stats", timeout=2).ok:
                return
        except requests.RequestException:
            pass
        time.sleep(2)
    raise RuntimeError("ComfyUI did not start on the hosted worker. Check its Modal log.")


@contextmanager
def observe_gpu(path):
    program = shutil.which("nvidia-smi")
    if not program:
        yield
        return
    with path.open("w", encoding="utf-8") as output:
        command = [program, "--query-gpu=utilization.gpu,memory.used", "--format=csv,noheader,nounits", "-l", "1"]
        try:
            monitor = subprocess.Popen(command, stdout=output, stderr=subprocess.DEVNULL)
        except OSError:
            yield
            return
        with monitor as process:
            try:
                yield
            finally:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()


def gpu_metrics(path):
    if not path.is_file():
        return {}
    samples = []
    for line in path.read_text(encoding="utf-8").splitlines():
        values = [value.strip() for value in line.split(",")]
        if len(values) == 2 and all(value.isdecimal() for value in values):
            samples.append(tuple(map(int, values)))
    if not samples:
        return {}
    return {"gpu_samples": len(samples), "gpu_mean": sum(row[0] for row in samples) / len(samples),
            "gpu_peak_memory_mib": max(row[1] for row in samples)}


def validate_volume(volume, shots, directions, *, drive_cast=None):
    images = json.loads(b"".join(volume.read_file("keyframes.json")))
    profiles = json.loads(b"".join(volume.read_file("profiles.json")))
    for shot in shots:
        names = shot["character_ids"]
        if not keys.drive_references(names, drive_cast or {}):
            missing = set(names) - images.get("references", {}).keys()
            if missing:
                raise ValueError(f"{shot['id']} needs a complete set of Drive portraits or Modal references. "
                                 f"Missing Modal references for {', '.join(sorted(missing))}.")
            if names and "character_workflows" in images and ",".join(names) not in images["character_workflows"]:
                raise ValueError(f"{shot['id']} needs a configured keyframe graph for {', '.join(names)}.")
        row = motion.direction({**shot, "shot": shot["id"]}, shot["prompt"], directions.get(shot["id"], {}))
        stages = {row["tier"]} - {"narration_detail"}
        if row["speech"]:
            stages.add("lip-sync")
        if row["foley"]:
            stages.add("foley")
        if missing_profiles := stages - profiles.keys():
            raise ValueError(f"{shot['id']} needs installed motion profiles for {', '.join(sorted(missing_profiles))}.")


def render(request, bundle):
    options = {"attempt": request["attempt"], "correction": request["correction"], "wait": 660}
    if request["step"] == "keyframe":
        config = takelab.read_json(CONFIG / "keyframes.json")
        folder, plan = keys.prepare(bundle)
        shot, _ = keys.attempt_folder(folder, plan, request["shot"], request["attempt"])
        profile = config
        names = shot["character_ids"]
        if names and "character_workflows" in config:
            profile = config["character_workflows"].get(",".join(names))
            if not profile:
                raise ValueError(f"Configure a keyframe graph for {', '.join(names)}.")
        refs = {name: CONFIG / file for name, file in config.get("references", {}).items()
                if name in names or not names and "character_workflows" not in config}
        result = keys.render(bundle, request["shot"], CONFIG / profile["workflow"], profile["output_node"],
                             profile["engine"], refs, **options)
        candidate = keys.verified_candidate(result.parent)
        for name, row in keys.references_for(shot, refs).items():
            if row["sha256"] != candidate["references"][name]:
                raise ValueError("The approved character reference changed during generation.")
            reference = folder / "references" / f"{row['sha256']}.{row['format'].lower()}"
            reference.parent.mkdir(exist_ok=True)
            if not reference.exists():
                keys.publish_file(reference, data=row["bytes"])
    else:
        plan = cloud.motion_plan(bundle)
        stage, shot_id = request["stage"], request["shot"]
        profiles = CONFIG / "profiles.json"
        if (stage == "animate" and request["attempt"] < motion.STORY_ANIMATION_ATTEMPTS
                and motion.selected(takelab.read_json(plan), shot_id)["tier"] == "narration_detail"):
            profiles = BUILTIN_PROFILES / "profiles-detail.json"
        if request["attempt"] == motion.WAN_RECOVERY_ATTEMPT:
            if not (CONFIG / "wan-recovery-ready.json").is_file():
                raise ValueError("Run TakeLab - Prepare motion model with wan_recovery first.")
            options.update(wan_profiles=BUILTIN_PROFILES / "profiles-wan-recovery.json", wait=960)
        if (stage == "animate" and os.getenv("TAKELAB_WAN_FLF") == "true"
                and motion.selected(takelab.read_json(plan), shot_id).get("end_image")):
            marker = CONFIG / "wan-flf-ready.json"
            if not marker.is_file() or takelab.read_json(marker).get("revision") != motion.WAN_RECOVERY_REVISION:
                raise ValueError("Run TakeLab - Prepare motion model with wan_flf first.")
            options.update(wan_flf_profiles=BUILTIN_PROFILES / "profiles-wan-flf.json", wait=540)
        motion.render(plan, shot_id, stage, profiles, alternate_profiles=BUILTIN_PROFILES / "profiles-detail.json", **options)


def checked_render(server, request, bundle, work):
    if request["step"] == "keyframe":
        keys.prepare(bundle)
    existing_submissions = set(bundle.rglob("submitting"))
    received = time.monotonic()
    reused = server.ensure_ready()
    ready = time.monotonic()
    status = "complete"
    usage = work / "gpu.csv"
    try:
        with observe_gpu(usage):
            render(request, bundle)
    except RejectedPicture as error:
        status = f"picture rejected ({error.code})"
    except TimeoutError:
        status = "timed out and its worker queue stopped"
        server.stop()
    except (ValueError, OSError, subprocess.SubprocessError, requests.RequestException) as error:
        frame = traceback.extract_tb(error.__traceback__)[-1]
        print(f"Shot failed inside the worker: {type(error).__name__} in "
              f"{Path(frame.filename).name}:{frame.lineno} ({frame.name})", flush=True)
        status = "failed"
        server.stop()
    except BaseException:
        server.stop()
        raise
    if server.media_size() > cloud.MAX_ARCHIVE:
        # Completed outputs are already inside the bundle and no job uses these scratch files now.
        server.clear_media()
    if status != "complete":
        for submission in set(bundle.rglob("submitting")) - existing_submissions:
            take = submission.parent
            if not any((take / marker).exists() for marker in ("keyframe.json", "result.json", "failure.json")):
                submission.unlink()
                (take / "job.json").unlink(missing_ok=True)
    return status, {"warm": reused, "startup_seconds": ready - received,
                    "render_seconds": time.monotonic() - ready, **gpu_metrics(usage)}


def upload_result(bundle, output, put_url):
    state = cloud.pack(bundle, output)
    try:
        with output.open("rb") as data:
            response = requests.put(put_url, data=data, timeout=(15, 300))
    except requests.RequestException:
        raise RuntimeError("The worker could not upload its signed R2 result.") from None
    if not response.ok:
        raise ValueError(f"R2 output upload failed with HTTP {response.status_code}.")
    return state


def shot(server, request, get_url, put_url):
    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="takeLab-modal-") as directory:
        work = Path(directory)
        archive, bundle = work / "input.zip", work / "bundle"
        transfer(get_url, archive)
        cloud.unpack(archive, bundle, request["state"])
        read = time.monotonic() - start
        status, stats = checked_render(server, request, bundle, work)
        rendered = time.monotonic()
        state = upload_result(bundle, work / "output.zip", put_url)
        return state, status, {**stats, "read_seconds": read, "write_seconds": time.monotonic() - rendered}


def batch(server, initial, get_url, jobs):
    if not 1 <= len(jobs) <= cloud.MOTION_BATCH_SIZE:
        raise ValueError("Choose a bounded animation batch.")
    with tempfile.TemporaryDirectory(prefix="takeLab-modal-batch-") as directory:
        work = Path(directory)
        archive, bundle = work / "input.zip", work / "bundle"
        started = time.monotonic()
        transfer(get_url, archive)
        cloud.unpack(archive, bundle, initial)
        read = time.monotonic() - started
        for index, (request, put_url) in enumerate(jobs):
            status, stats = checked_render(server, request, bundle, work)
            rendered = time.monotonic()
            state = upload_result(bundle, work / "output.zip", put_url)
            yield index, state, status, {**stats, "read_seconds": read if index == 0 else 0,
                                        "write_seconds": time.monotonic() - rendered}


class ComfyServer:
    def __init__(self, work):
        self.media = (work / "comfy-input", work / "comfy-output")
        self.process = None

    def ensure_ready(self):
        if self.process is not None and self.process.poll() is None:
            return True
        self.clear_media()
        command = [sys.executable, COMFY, "--listen", "127.0.0.1", "--port", "8188",
                   "--output-directory", str(self.media[1]), "--input-directory", str(self.media[0])]
        configs = [CONFIG / "extra_model_paths.yaml", CONFIG / "extra_motion_model_paths.yaml",
                   CONFIG / "extra_wan_recovery_model_paths.yaml", CONFIG / "extra_wan_flf_model_paths.yaml"]
        if paths := [str(config) for config in configs if config.is_file()]:
            command += ["--extra-model-paths-config", *paths]
        self.process = subprocess.Popen(command, cwd=Path(COMFY).parent)
        try:
            wait_ready(self.process)
        except Exception:
            self.stop()
            raise
        return False

    def clear_media(self):
        for directory in self.media:
            if directory.is_dir():
                shutil.rmtree(directory)
            directory.mkdir()

    def media_size(self):
        return sum(path.stat().st_size for directory in self.media for path in directory.rglob("*") if path.is_file())

    def stop(self):
        if self.process is not None:
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=5)
            self.process = None


if IMAGE and VOLUME:
    registry_name = os.getenv("TAKELAB_COMFY_REGISTRY_SECRET")
    registry = modal.Secret.from_name(registry_name) if registry_name else None
    worker_image = (modal.Image.from_registry(IMAGE, secret=registry)
                    .pip_install_from_requirements(str(cloud.ROOT / "requirements.txt"))
                    # The storyboard import reads the adjacent story catalog at worker startup.
                    .add_local_python_source("foliocase", ignore=[])
                    .add_local_dir(str(cloud.ROOT / "docker/takelab-comfy/motion-pilot"), PROFILES_MOUNT))

    @app.cls(image=worker_image, gpu="L40S", timeout=1200, max_containers=1, scaledown_window=30,
             env={"TAKELAB_COMFY_ENTRY": COMFY, "TAKELAB_COMFY_IMAGE": IMAGE, "TAKELAB_MODAL_VOLUME": VOLUME,
                  "TAKELAB_WAN_FLF": os.getenv("TAKELAB_WAN_FLF", "")},
             volumes={CONFIG_MOUNT: modal.Volume.from_name(VOLUME).with_mount_options(read_only=True)})
    class Worker:
        @modal.enter()
        def start(self):
            require_media_tools()
            self.work = tempfile.TemporaryDirectory(prefix="takeLab-comfy-")
            self.server = ComfyServer(Path(self.work.name))

        @modal.method()
        def run(self, request, get_url, put_url):
            return shot(self.server, request, get_url, put_url)

        @modal.method(is_generator=True)
        def render_batch(self, initial, get_url, jobs):
            yield from batch(self.server, initial, get_url, jobs)

        @modal.exit()
        def stop(self):
            self.server.stop()
            self.work.cleanup()


@app.local_entrypoint()
def main():
    if not IMAGE or not VOLUME:
        raise ValueError("Configure TAKELAB_COMFY_IMAGE and TAKELAB_MODAL_VOLUME for the GPU job.")
    hosted = Worker()
    worker = hosted.run.remote
    volume = modal.Volume.from_name(VOLUME)
    if os.getenv("TAKELAB_WAN_FLF") == "true":
        files = {entry.path.lstrip("/") for entry in volume.listdir("/")}
        if "wan-flf-ready.json" not in files:
            raise ValueError("Run TakeLab - Validate and prepare motion with validate_and_install_wan_flf first.")
        ready = json.loads(b"".join(volume.read_file("wan-flf-ready.json")))
        if ready.get("revision") != motion.WAN_RECOVERY_REVISION:
            raise ValueError("Install the current Wan first/last model revision before this pilot.")

    def validate(shots, directions, **options):
        validate_volume(volume, shots, directions, **options)

    def require_wan():
        if "wan-recovery-ready.json" not in {entry.path.lstrip("/") for entry in volume.listdir("/")}:
            raise ValueError("Run TakeLab - Prepare motion model with wan_recovery first.")
        ready = json.loads(b"".join(volume.read_file("wan-recovery-ready.json")))
        if ready.get("revision") != motion.WAN_RECOVERY_REVISION:
            raise ValueError("Prepare the current Wan recovery model on the Modal Volume.")

    if episode := os.getenv("TAKELAB_DAILY_EPISODE"):
        from foliocase.trials import takelab_daily

        volume_files = {entry.path.lstrip("/") for entry in volume.listdir("/")}
        missing = {"keyframes.json", "profiles.json"} - volume_files
        if missing:
            raise ValueError(f"Prepare the daily Modal Volume files first: {', '.join(sorted(missing))}.")
        if os.getenv("TAKELAB_DAILY_FULL_EPISODE") == "true":
            from foliocase.trials.takelab_cast import load_episode_cast
            use_wan = os.getenv("TAKELAB_WAN_RECOVERY") == "true"
            if use_wan:
                require_wan()
            batch_worker = hosted.render_batch.remote_gen if os.getenv("TAKELAB_BATCH_MOTION") == "true" else None
            takelab_daily.run_episode(episode, worker, validate=validate, load_cast=load_episode_cast, use_wan=use_wan,
                                      batch_worker=batch_worker, pilot=os.getenv("TAKELAB_PILOT") in {"batch", "wan_flf"})
        else:
            takelab_daily.run(episode, worker, validate=validate)
    else:
        request = cloud.parse_request(os.environ["TAKELAB_REQUEST"])
        if request["step"] == "compare":
            from foliocase.trials import takelab_daily

            takelab_daily.compare(request["state"], worker, Path("output/trials/takelab-comparison"), validate=validate)
        elif request["step"] == "recover-motion":
            from foliocase.trials import takelab_daily

            require_wan()
            takelab_daily.recover_wan_shot(request["state"], request["shot"], request["correction"], worker,
                                         Path("output/trials/takelab-motion-recovery"))
        else:
            cloud.dispatch(request, worker)
