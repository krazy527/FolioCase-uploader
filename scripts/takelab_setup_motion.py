"""Install the pinned TakeLab narration motion profile in a Modal Volume."""

import hashlib
import os
from pathlib import Path
from urllib.request import urlopen

import modal


MODELS = (
    ("checkpoints/ltx-video-2b-v0.9.5.safetensors", "Lightricks/LTX-Video",
     "8984fa25007f376c1a299016d0957a37a2f797bb", 6_340_729_500,
     "720d15c9f19f7d0f6b2a92bbbc34410e2cfb2f6856a100b38f734fbf973d4adf"),
    ("text_encoders/t5xxl_fp16.safetensors", "comfyanonymous/flux_text_encoders",
     "6af2a98e3f615bdfa612fbd85da93d1ed5f69ef5", 9_787_841_024,
     "6e480b09fae049a72d2a8c5fbccb8d3e92febeb233bbe9dfe7256958a9167635"),
)
TEMPLATES = Path(__file__).resolve().parents[1] / "docker/takelab-comfy/motion-pilot"
VOLUME = os.getenv("TAKELAB_MODAL_VOLUME", "").strip()
MOUNT = Path("/takelab-config")
app = modal.App("foliocase-takelab-motion-setup")


def install_model(path, repository, revision, size, digest):
    target = MOUNT / path
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        with target.open("rb") as source:
            if target.stat().st_size != size or hashlib.file_digest(source, "sha256").hexdigest() != digest:
                raise ValueError(f"The existing {path} differs from the pinned model.")
        return
    url = f"https://huggingface.co/{repository}/resolve/{revision}/{target.name}"
    candidate = target.with_name(f".{target.name}.part")
    try:
        checksum = hashlib.sha256()
        with urlopen(url, timeout=120) as source, candidate.open("wb") as output:
            while chunk := source.read(8 * 1024**2):
                output.write(chunk)
                checksum.update(chunk)
                if output.tell() > size:
                    raise ValueError(f"{path} exceeds its pinned size.")
        if candidate.stat().st_size != size or checksum.hexdigest() != digest:
            raise ValueError(f"{path} failed its pinned size or SHA-256 check.")
        candidate.replace(target)
    finally:
        candidate.unlink(missing_ok=True)


def setup():
    if not (MOUNT / "keyframes.json").is_file():
        raise ValueError("Run TakeLab - Prepare first keyframe model on this Volume first.")
    config = Path("/opt/takelab-motion-pilot")
    files = ["ltx-2b-i2v.json", "extra_motion_model_paths.yaml", "profiles.json"]
    for name in files:
        target = MOUNT / name
        if target.exists() and target.read_bytes() != (config / name).read_bytes():
            raise ValueError(f"The Volume already contains different settings in {name}.")
    volume = modal.Volume.from_name(os.environ["TAKELAB_PILOT_VOLUME"])
    for model in MODELS:
        install_model(*model)
        volume.commit()
        print(f"Verified {model[0]}.", flush=True)
    for name in files:
        target = MOUNT / name
        if not target.exists():
            with target.open("xb") as output:
                output.write((config / name).read_bytes())
    volume.commit()
    print("TakeLab narration_fast profile and motion weights are ready in the Modal Volume.", flush=True)


if VOLUME:
    volume = modal.Volume.from_name(VOLUME)
    image = modal.Image.debian_slim(python_version="3.11").add_local_dir(str(TEMPLATES), "/opt/takelab-motion-pilot")
    run_setup = app.function(image=image, timeout=3600, max_containers=1, volumes={str(MOUNT): volume},
                             env={"TAKELAB_PILOT_VOLUME": VOLUME})(setup)


@app.local_entrypoint()
def main():
    if not VOLUME:
        raise ValueError("Set TAKELAB_MODAL_VOLUME to the existing Modal Volume name.")
    run_setup.remote()
