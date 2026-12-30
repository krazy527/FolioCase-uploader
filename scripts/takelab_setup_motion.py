"""Install the pinned TakeLab narration motion profile in a Modal Volume."""

import hashlib
import json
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
WAN_REPOSITORY = "Comfy-Org/Wan_2.2_ComfyUI_Repackaged"
WAN_REVISION = "c4f60d30c55a624e35427060fdd217579a6c1d77"
WAN_MODELS = (
    ("diffusion_models/wan2.2_ti2v_5B_fp16.safetensors", 9_999_658_848,
     "456f901338bd9eadbded3828b819109a9b68e8a525ca5cf8d0049a69fcfeca1e"),
    ("text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors", 6_735_906_897,
     "c3355d30191f1f066b26d93fba017ae9809dce6c627dda5f6a66eaa651204f68"),
    ("vae/wan2.2_vae.safetensors", 1_409_400_960,
     "e40321bd36b9709991dae2530eb4ac303dd168276980d3e9bc4b6e2b75fed156"),
)
WAN_FLF_MODELS = (
    ("diffusion_models/wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors", 14_294_742_832,
     "6122e79d55e0f235698d11d657f3b196c5273c830da00b2b013c5a048d5e6a42"),
    ("diffusion_models/wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors", 14_294_742_832,
     "5471a457b6ac404202a5fbe6c11595a3d5641fc766b00f38763f72303fffc21e"),
    ("loras/wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors", 1_226_977_424,
     "d176c808d6fc461999b68e321efcb7501b20b8c3797523ed0df14f7d1deff11e"),
    ("loras/wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors", 1_226_977_424,
     "024f21de095bc8fad9809ded3e9e49a2e170dcf27075da8145ba7d60d8aab7f9"),
    ("vae/wan_2.1_vae.safetensors", 253_815_318,
     "2fc39d31359a4b0a64f55876d8ff7fa8d780956ae2cb13463b0223e15148976b"),
    WAN_MODELS[1],
)
TEMPLATES = Path(__file__).resolve().parents[1] / "docker/takelab-comfy/motion-pilot"
VOLUME = os.getenv("TAKELAB_MODAL_VOLUME", "").strip()
MOUNT = Path("/takelab-config")
app = modal.App("foliocase-takelab-motion-setup")


def install_model(path, repository, revision, size, digest, *, remote_path=None):
    target = MOUNT / path
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        with target.open("rb") as source:
            if target.stat().st_size != size or hashlib.file_digest(source, "sha256").hexdigest() != digest:
                raise ValueError(f"The existing {path} differs from the pinned model.")
        return
    url = f"https://huggingface.co/{repository}/resolve/{revision}/{remote_path or target.name}"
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


def setup(profile):
    if not (MOUNT / "keyframes.json").is_file():
        raise ValueError("Run TakeLab - Prepare first keyframe model on this Volume first.")
    config = Path("/opt/takelab-motion-pilot")
    if profile in {"wan_recovery", "wan_flf"}:
        volume = modal.Volume.from_name(os.environ["TAKELAB_PILOT_VOLUME"])
        models = WAN_FLF_MODELS if profile == "wan_flf" else WAN_MODELS
        subdirectory = profile.replace("_", "-")
        for path, size, digest in models:
            install_model(f"{subdirectory}/{path}", WAN_REPOSITORY, WAN_REVISION, size, digest,
                          remote_path=f"split_files/{path}")
            volume.commit()
            print(f"Verified {path}.", flush=True)
        filename = f"extra_{profile}_model_paths.yaml"
        (MOUNT / filename).write_bytes((config / filename).read_bytes())
        (MOUNT / f"{subdirectory}-ready.json").write_text(json.dumps({"revision": WAN_REVISION}), encoding="utf-8")
        volume.commit()
        print(f"The optional {profile} profile is ready for a private shot test.", flush=True)
        return
    if profile != "narration_fast":
        raise ValueError("Choose narration_fast, wan_recovery or wan_flf.")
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
def main(profile: str = "narration_fast"):
    if not VOLUME:
        raise ValueError("Set TAKELAB_MODAL_VOLUME to the existing Modal Volume name.")
    run_setup.remote(profile)
