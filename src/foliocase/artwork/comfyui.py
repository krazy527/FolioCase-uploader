"""HTTP transport for an explicitly selected local ComfyUI server."""

import re
import time
from pathlib import PurePosixPath

MAX_IMAGE_BYTES = 16_000_000
MAX_VIDEO_BYTES = 128_000_000
MAX_AUDIO_BYTES = 16_000_000
PROMPT_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")


class ExecutionError(ValueError):
    """The server reported a terminal execution failure for this prompt."""


class ComfyUI:
    def __init__(self, port, session):
        if not 1 <= port <= 65535:
            raise ValueError("Enter a valid loopback ComfyUI port.")
        self.base = f"http://127.0.0.1:{port}"
        self.session = session
        self.session.trust_env = False

    def request(self, method, route, **options):
        response = self.session.request(method, self.base + route, timeout=15, allow_redirects=False, **options)
        if not 200 <= response.status_code < 300:
            response.close()
            raise ValueError(f"ComfyUI returned HTTP {response.status_code} for {route}.")
        return response

    def upload(self, name, image, mime):
        with self.request("POST", "/upload/image", files={"image": (name, image, mime)},
                          data={"type": "input", "overwrite": "true"}) as response:
            saved = response.json()
        if saved.get("name") != name or saved.get("subfolder") or saved.get("type") != "input":
            raise ValueError("ComfyUI did not store the reference under its expected name.")
        return name

    def submit(self, graph):
        with self.request("POST", "/prompt", json={"prompt": graph}) as response:
            prompt_id = response.json().get("prompt_id", "")
        if not isinstance(prompt_id, str) or not PROMPT_ID.fullmatch(prompt_id):
            raise ValueError("ComfyUI did not return a usable prompt ID. Check its queue before retrying.")
        return prompt_id

    def image(self, prompt_id, node, wait_seconds):
        return self.output(prompt_id, node, "image", wait_seconds)

    def output(self, prompt_id, node, kind, wait_seconds):
        slots, suffixes, limit = {
            "image": (("images",), {".png", ".jpg", ".jpeg"}, MAX_IMAGE_BYTES),
            "video": (("images", "gifs"), {".mp4"}, MAX_VIDEO_BYTES),
            "audio": (("audio",), {".wav", ".flac"}, MAX_AUDIO_BYTES),
        }[kind]
        if not isinstance(prompt_id, str) or not PROMPT_ID.fullmatch(prompt_id):
            raise ValueError("Invalid saved ComfyUI prompt ID.")
        deadline = time.monotonic() + wait_seconds
        while True:
            with self.request("GET", f"/history/{prompt_id}") as response:
                job = response.json().get(prompt_id, {})
            if job.get("status", {}).get("status_str") == "error":
                raise ExecutionError(f"ComfyUI failed prompt {prompt_id}. Check the local server history.")
            if job.get("status", {}).get("completed"):
                saved = job.get("outputs", {}).get(node, {})
                items = [item for slot in slots for item in saved.get(slot, [])]
                if len(items) != 1 or items[0].get("type") != "output":
                    raise ExecutionError(f"The selected node must deliver exactly one saved {kind}.")
                select = {key: items[0].get(key, "") for key in ("filename", "type", "subfolder")}
                filename, subfolder = select["filename"], select["subfolder"]
                if (not filename or "/" in filename or "\\" in filename or "\\" in subfolder
                        or PurePosixPath(filename).suffix.lower() not in suffixes
                        or PurePosixPath(subfolder).is_absolute() or ".." in PurePosixPath(subfolder).parts):
                    raise ExecutionError(f"The selected node returned an invalid {kind} filename.")
                with self.request("GET", "/view", params=select, stream=True) as response:
                    raw = bytearray()
                    for chunk in response.iter_content(65_536):
                        raw.extend(chunk)
                        if len(raw) > limit:
                            raise ExecutionError(f"The ComfyUI {kind} exceeds its download limit.")
                return bytes(raw)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"ComfyUI prompt {prompt_id} is pending. Run the same command to resume polling.")
            time.sleep(min(1, remaining))
