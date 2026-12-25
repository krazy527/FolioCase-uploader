"""HTTP transport for an explicitly selected local ComfyUI server."""

import re
import time

MAX_IMAGE_BYTES = 16_000_000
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
        if not isinstance(prompt_id, str) or not PROMPT_ID.fullmatch(prompt_id):
            raise ValueError("Invalid saved ComfyUI prompt ID.")
        deadline = time.monotonic() + wait_seconds
        while True:
            with self.request("GET", f"/history/{prompt_id}") as response:
                job = response.json().get(prompt_id, {})
            if job.get("status", {}).get("status_str") == "error":
                raise ExecutionError(f"ComfyUI failed prompt {prompt_id}. Check the local server history.")
            if job.get("status", {}).get("completed"):
                images = job.get("outputs", {}).get(node, {}).get("images", [])
                if len(images) != 1 or images[0].get("type") != "output" or not images[0].get("filename"):
                    raise ExecutionError("The selected SaveImage node must deliver exactly one saved image.")
                select = {key: images[0].get(key, "") for key in ("filename", "type", "subfolder")}
                with self.request("GET", "/view", params=select, stream=True) as response:
                    raw = bytearray()
                    for chunk in response.iter_content(65_536):
                        raw.extend(chunk)
                        if len(raw) > MAX_IMAGE_BYTES:
                            raise ExecutionError("The ComfyUI image exceeds the keyframe size limit.")
                return bytes(raw)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"ComfyUI prompt {prompt_id} is pending. Run the same command to resume polling.")
            time.sleep(min(1, remaining))
