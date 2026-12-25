"""Seed a Modal Volume with the pinned TakeLab first-keyframe pilot."""

import hashlib
import os
from pathlib import Path
from urllib.request import urlopen

import modal


MODEL = "flux1-schnell-fp8.safetensors"
REVISION = "1b9a9220e849bf08835aaef57e1ce6723db32bf0"
DIGEST = "ead426278b49030e9da5df862994f25ce94ab2ee4df38b556ddddb3db093bf72"
SIZE = 17_236_328_572
URL = f"https://huggingface.co/Comfy-Org/flux1-schnell/resolve/{REVISION}/{MODEL}"
TEMPLATES = Path(__file__).resolve().parents[1] / "docker/takelab-comfy/keyframe-pilot"
VOLUME = os.getenv("TAKELAB_MODAL_VOLUME", "").strip()
MOUNT = Path("/takelab-config")
app = modal.App("foliocase-takelab-keyframe-setup")


def install_model(target):
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        with target.open("rb") as source:
            if target.stat().st_size != SIZE or hashlib.file_digest(source, "sha256").hexdigest() != DIGEST:
                raise ValueError("The existing pilot checkpoint differs from the pinned model.")
        return
    candidate = target.with_name(f".{MODEL}.part")
    try:
        digest = hashlib.sha256()
        with urlopen(URL, timeout=120) as source, candidate.open("wb") as output:
            while chunk := source.read(8 * 1024**2):
                output.write(chunk)
                digest.update(chunk)
                if output.tell() > SIZE:
                    raise ValueError("Model download exceeds the expected size.")
        if candidate.stat().st_size != SIZE or digest.hexdigest() != DIGEST:
            raise ValueError("Model download failed the pinned size or SHA-256 check.")
        if target.exists():
            install_model(target)
        else:
            candidate.replace(target)
    finally:
        candidate.unlink(missing_ok=True)


def setup():
    config = Path("/opt/takelab-keyframe-pilot")
    files = ["flux-schnell-keyframe.json", "extra_model_paths.yaml", "keyframes.json"]
    for name in files:
        target = MOUNT / name
        if target.exists() and target.read_bytes() != (config / name).read_bytes():
            raise ValueError(f"The Volume already contains different settings in {name}.")
    install_model(MOUNT / "checkpoints" / MODEL)
    for name in files:
        target = MOUNT / name
        if not target.exists():
            with target.open("xb") as output:
                output.write((config / name).read_bytes())
    # Resolve the mounted Volume inside the remote process before committing it.
    modal.Volume.from_name(os.environ["TAKELAB_PILOT_VOLUME"]).commit()
    print("Verified FLUX Schnell checkpoint and pilot keyframe config are ready in the Modal Volume.", flush=True)


if VOLUME:
    volume = modal.Volume.from_name(VOLUME)
    image = modal.Image.debian_slim(python_version="3.11").add_local_dir(str(TEMPLATES), "/opt/takelab-keyframe-pilot")
    run_setup = app.function(image=image, timeout=2700, max_containers=1, volumes={str(MOUNT): volume},
                             env={"TAKELAB_PILOT_VOLUME": VOLUME})(setup)


@app.local_entrypoint()
def main():
    if not VOLUME:
        raise ValueError("Set TAKELAB_MODAL_VOLUME to the existing Modal Volume name.")
    run_setup.remote()
