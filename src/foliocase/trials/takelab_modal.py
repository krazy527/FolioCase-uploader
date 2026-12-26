"""Run one selected TakeLab shot on Modal with a trusted ComfyUI image."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import modal
import requests

from foliocase.trials import takelab, takelab_cloud as cloud, takelab_keyframes as keys, takelab_motion as motion
from foliocase.video.media_tools import require_media_tools


IMAGE = os.getenv("TAKELAB_COMFY_IMAGE", "")
VOLUME = os.getenv("TAKELAB_MODAL_VOLUME", "")
CONFIG = Path("/takelab-config")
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


def render(request, bundle):
    options = {"attempt": request["attempt"], "correction": request["correction"], "wait": 660}
    if request["step"] == "keyframe":
        config = takelab.read_json(CONFIG / "keyframes.json")
        refs = {name: CONFIG / file for name, file in config.get("references", {}).items()}
        keys.render(bundle, request["shot"], CONFIG / config["workflow"], config["output_node"], config["engine"], refs,
                    **options)
    else:
        motion.render(cloud.motion_plan(bundle), request["shot"], request["stage"], CONFIG / "profiles.json", **options)


def shot(request, get_url, put_url):
    require_media_tools()
    with tempfile.TemporaryDirectory(prefix="takeLab-modal-") as directory:
        work = Path(directory)
        archive, bundle, output = work / "input.zip", work / "bundle", work / "output.zip"
        transfer(get_url, archive)
        cloud.unpack(archive, bundle, request["state"])
        if request["step"] == "keyframe":
            keys.prepare(bundle)
        existing_submissions = set(bundle.rglob("submitting"))
        command = [sys.executable, COMFY, "--listen", "127.0.0.1", "--port", "8188",
                   "--output-directory", str(work / "comfy-output"), "--input-directory", str(work / "comfy-input")]
        configs = [CONFIG / "extra_model_paths.yaml", CONFIG / "extra_motion_model_paths.yaml"]
        if paths := [str(config) for config in configs if config.is_file()]:
            command += ["--extra-model-paths-config", *paths]
        with subprocess.Popen(command, cwd=Path(COMFY).parent) as process:
            try:
                wait_ready(process)
                status = "complete"
                try:
                    render(request, bundle)
                except TimeoutError:
                    # This worker tears down its queue at the end of its invocation.
                    status = "timed out and its worker queue stopped"
                except (ValueError, OSError, subprocess.SubprocessError, requests.RequestException) as error:
                    print(f"Shot failed inside the worker: {type(error).__name__}", flush=True)
                    status = "failed"
            finally:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
        # Unfinished prompts live only in this terminated container. Keep their locked requests for retry.
        for submission in set(bundle.rglob("submitting")) - existing_submissions:
            take = submission.parent
            if not any((take / marker).exists() for marker in ("keyframe.json", "result.json", "failure.json")):
                submission.unlink()
                (take / "job.json").unlink(missing_ok=True)
        state = cloud.pack(bundle, output)
        try:
            with output.open("rb") as data:
                response = requests.put(put_url, data=data, timeout=(15, 300))
        except requests.RequestException:
            raise RuntimeError("The worker could not upload its signed R2 result.") from None
        if not response.ok:
            raise ValueError(f"R2 output upload failed with HTTP {response.status_code}.")
        return state, status


if IMAGE and VOLUME:
    registry_name = os.getenv("TAKELAB_COMFY_REGISTRY_SECRET")
    registry = modal.Secret.from_name(registry_name) if registry_name else None
    worker_image = (modal.Image.from_registry(IMAGE, secret=registry)
                    .pip_install_from_requirements(str(cloud.ROOT / "requirements.txt"))
                    .add_local_python_source("foliocase"))
    run_shot = app.function(image=worker_image, gpu="L40S", timeout=1200, max_containers=1,
                            env={"TAKELAB_COMFY_ENTRY": COMFY},
                            volumes={str(CONFIG): modal.Volume.from_name(VOLUME).with_mount_options(read_only=True)})(shot)


@app.local_entrypoint()
def main():
    if not IMAGE or not VOLUME:
        raise ValueError("Configure TAKELAB_COMFY_IMAGE and TAKELAB_MODAL_VOLUME for the GPU job.")
    if episode := os.getenv("TAKELAB_DAILY_EPISODE"):
        from foliocase.trials import takelab_daily

        volume_files = {entry.path.lstrip("/") for entry in modal.Volume.from_name(VOLUME).listdir("/")}
        missing = {"keyframes.json", "profiles.json"} - volume_files
        if missing:
            raise ValueError(f"Prepare the daily Modal Volume files first: {', '.join(sorted(missing))}.")
        takelab_daily.run(episode, run_shot.remote)
    else:
        cloud.dispatch(cloud.parse_request(os.environ["TAKELAB_REQUEST"]), run_shot.remote)
