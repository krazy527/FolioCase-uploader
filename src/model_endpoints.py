"""NVIDIA trial endpoints and configurable production review inference."""

import base64
import binascii
import http.client
import json
import urllib.error
import urllib.request

import cost_receipt as cost


NVIDIA_TEXT_MODEL = "nvidia/nemotron-3-ultra-550b-a55b"
NVIDIA_TRIAL_CHAT = "https://integrate.api.nvidia.com/v1/chat/completions"
NVIDIA_HOSTED_ADVISORY_FALLBACK = "qwen/qwen3.5-122b-a10b"
NVIDIA_IMAGE_MODELS = {
    "klein": ("black-forest-labs/flux.2-klein-4b", 4),
    "schnell": ("black-forest-labs/flux.1-schnell", 4),
    "dev": ("black-forest-labs/flux.1-dev", 50),
}


class ModelUnavailable(RuntimeError):
    def __init__(self, message, *, retryable=False, transport_failure=False):
        super().__init__(message)
        self.retryable = retryable or transport_failure
        self.transport_failure = transport_failure


class RejectRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def post_json(url, headers, payload, *, timeout, follow_redirects=True):
    request = urllib.request.Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"), headers={
        "Content-Type": "application/json", "Accept": "application/json", **headers,
    }, method="POST")
    try:
        opener = urllib.request.urlopen if follow_redirects else urllib.request.build_opener(RejectRedirects).open
        with opener(request, timeout=timeout) as response:
            return json.loads(response.read(20 * 1024 * 1024 + 1))
    except urllib.error.HTTPError as error:
        error.close()
        raise ModelUnavailable(f"HTTP {error.code}", transport_failure=error.code in {502, 503, 504}) from None
    except (OSError, ValueError, http.client.HTTPException) as error:
        reason = error.reason if isinstance(error, urllib.error.URLError) else error
        if isinstance(reason, (TimeoutError, ConnectionError)):
            raise ModelUnavailable(type(reason).__name__, transport_failure=True) from None
        raise ModelUnavailable(type(error).__name__) from None


def ask_nvidia(key, model, prompt, validator, *, timeout, max_tokens, review_endpoint=None):
    instructions = "Follow the editorial brief and return only the requested JSON object."
    request = {
        "model": model, "messages": [{"role": "system", "content": instructions}, {"role": "user", "content": prompt}],
        "max_tokens": max_tokens, "temperature": .4, "stream": False,
    }
    if review_endpoint is None or (review_endpoint.rstrip("/") == NVIDIA_TRIAL_CHAT
                                   and model in {NVIDIA_TEXT_MODEL, NVIDIA_HOSTED_ADVISORY_FALLBACK}):
        request["chat_template_kwargs"] = {"enable_thinking": False}
    usage_row = cost.text_attempt("NVIDIA", model)
    payload = post_json(review_endpoint or NVIDIA_TRIAL_CHAT, {"Authorization": f"Bearer {key}"}, request,
                        timeout=timeout, follow_redirects=review_endpoint is None)
    try:
        usage = payload.get("usage") or {}
        usage = usage if isinstance(usage, dict) else {}
        cost.tokens(usage_row, usage.get("prompt_tokens"), usage.get("completion_tokens"), prompt=instructions + "\n" + prompt)
        choice = payload["choices"][0]
        if choice.get("finish_reason") == "length":
            raise ModelUnavailable(f"response hit the {max_tokens}-token limit")
        content = choice["message"].get("content")
        if not isinstance(content, str) or not content.strip():
            raise ModelUnavailable("no final answer text in chat completion", retryable=True)
        answer = content.strip()
    except (ValueError, KeyError, TypeError, IndexError, AttributeError) as error:
        raise ModelUnavailable(f"invalid chat completion envelope ({type(error).__name__})") from None
    cost.tokens(usage_row, answer=answer)
    if answer.startswith("```") and answer.endswith("```") and "\n" in answer:
        answer = answer.split("\n", 1)[1][:-3].strip()
    try:
        result = json.loads(answer)
    except json.JSONDecodeError as error:
        raise ModelUnavailable(f"invalid answer JSON (line {error.lineno}, column {error.colno})", retryable=True) from None
    try:
        validator(result)
        return result
    except (ValueError, KeyError, TypeError, IndexError, AttributeError) as error:
        detail = " ".join(str(error).split())[:160] if isinstance(error, ValueError) else type(error).__name__
        raise ModelUnavailable(f"answer failed validation ({detail})", retryable=True) from None


def nvidia_art(key, choice, prompt, seed):
    model, steps = NVIDIA_IMAGE_MODELS[choice]
    payload = {"prompt": prompt[:10000], "width": 1344, "height": 768, "steps": steps, "samples": 1}
    if choice != "klein":
        payload.update(mode="base", seed=seed, cfg_scale=5 if choice == "dev" else 0)
    cost.media_attempt("nvidia_art", target=(seed, hash(prompt)))
    response = post_json(f"https://ai.api.nvidia.com/v1/genai/{model}", {"Authorization": f"Bearer {key}"},
                         payload, timeout=45 if choice == "dev" else 25)
    try:
        artifact = response["artifacts"][0]
        if artifact.get("finishReason", "SUCCESS") != "SUCCESS":
            raise ModelUnavailable("image was unavailable or filtered")
        return base64.b64decode(artifact["base64"], validate=True)
    except (KeyError, TypeError, IndexError, AttributeError, binascii.Error):
        raise ModelUnavailable("invalid image response") from None
