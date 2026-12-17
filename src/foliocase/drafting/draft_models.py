"""Text provider requests, retry policy and advisory fallback."""

import http.client
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from foliocase.services import cost_receipt as cost
from foliocase.editorial.editorial_suggestions import SUGGESTIONS_SCHEMA
from foliocase.services.retry_timing import retry_after_seconds


GEMINI_MODELS = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite")
GEMINI_RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}
GEMINI_PASS_TIMEOUT = 300
GEMINI_MAX_RETRY_DELAY = 60
NARRATION_REPAIR_TIMEOUT = 120
OPENAI_OUTLINE_MODEL = "gpt-6.2-sol"
OPENAI_SCRIPT_MODEL = "gpt-6.2-sol"
OPENAI_REQUEST_TIMEOUT = 180
SCRIPT_PROGRESS_FILE = "script_progress.json"
SCRIPT_PASS_ERRORS = (ValueError, TypeError, KeyError, IndexError, AttributeError)


def ask_gemini(prompt, validator, *, timeout=GEMINI_PASS_TIMEOUT, api_key=None,
               models=None, temperature=None, stage=None, schema=None, model_cooldowns=None, return_model=False):
    key = (os.environ.get("GEMINI_API_KEY", "") if api_key is None else api_key).strip()
    if not key:
        raise RuntimeError("Set GEMINI_API_KEY to run Gemini script generation.")
    headers = {"Content-Type": "application/json", "x-goog-api-key": key}
    started = time.monotonic()
    deadline = started + timeout
    models = GEMINI_MODELS if models is None else models
    cooldowns = {} if model_cooldowns is None else model_cooldowns
    models = dict.fromkeys(sorted(models, key=lambda model: max(started, cooldowns.get(model, 0))), 0)
    generation = {"responseMimeType": "application/json", "maxOutputTokens": 16384}
    if schema is not None:
        generation["responseJsonSchema"] = schema
    if temperature is not None:
        generation["temperature"] = temperature
    pass_name = stage or "script pass"
    failures = {}
    last_error = None
    validation_feedback = ""
    schema_rejected = set()
    for attempt in range(2):
        retry_models = {}
        for model, ready_at in models.items():
            now = time.monotonic()
            if max(now, ready_at) >= deadline:
                break
            if ready_at > now:
                time.sleep(ready_at - now)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                request_prompt = prompt
                if validation_feedback:
                    request_prompt += (
                        "\n\nA previous answer was rejected by the validator. Correct this issue "
                        f"while fulfilling the original request: {validation_feedback}"
                    )
                settings = generation
                if model in schema_rejected:
                    settings = {name: value for name, value in generation.items() if name != "responseJsonSchema"}
                body = json.dumps({
                    "contents": [{"parts": [{"text": request_prompt}]}],
                    "generationConfig": settings,
                }, ensure_ascii=False).encode("utf-8")
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
                request = urllib.request.Request(url, data=body, headers=headers, method="POST")
                usage_row = cost.text_attempt("Gemini", model, retry=bool(attempt))
                with urllib.request.urlopen(request, timeout=min(150, remaining)) as response:
                    payload = json.load(response)
                usage = payload.get("usageMetadata") or {}
                usage = usage if isinstance(usage, dict) else {}
                candidates = usage.get("candidatesTokenCount")
                thoughts = usage.get("thoughtsTokenCount", 0)
                output_tokens = candidates + thoughts if type(candidates) is int and type(thoughts) is int else None
                cost.tokens(usage_row, usage.get("promptTokenCount"), output_tokens, prompt=request_prompt)
                candidate = payload["candidates"][0]
                if candidate.get("finishReason") != "STOP":
                    raise ValueError(f"Gemini finish reason: {candidate.get('finishReason')}")
                answer = "".join(part["text"] for part in candidate["content"]["parts"] if not part.get("thought"))
                cost.tokens(usage_row, answer=answer)
                result = json.loads(answer)
                validator(result)
                cooldowns.pop(model, None)
                if stage:
                    print(f"{stage}: {model} returned a validated response.", flush=True)
                return (result, model) if return_model else result
            except (OSError, http.client.HTTPException, *SCRIPT_PASS_ERRORS) as error:
                schema_error = False
                if isinstance(error, urllib.error.HTTPError):
                    if error.code == 503:
                        # Prefer the other model for subsequent passes, without dropping this fallback.
                        cooldowns[model] = time.monotonic() + 60
                    if error.code == 400 and schema is not None and model not in schema_rejected:
                        # A schema rejected by the API can fall back to JSON mode, still using the same validator.
                        try:
                            message = json.loads(error.read(8192)).get("error", {}).get("message", "")
                            if isinstance(message, str) and "schema" in message.casefold():
                                schema_error = True
                                schema_rejected.add(model)
                                retry_models[model] = time.monotonic()
                        except (OSError, http.client.HTTPException, *SCRIPT_PASS_ERRORS):
                            pass
                    if error.code in GEMINI_RETRYABLE_STATUS:
                        hint = retry_after_seconds(error.headers)
                        if hint is None and error.code == 429:
                            try:
                                details = json.loads(error.read(8192)).get("error", {}).get("details", [])
                                delay = next((item["retryDelay"] for item in details
                                              if isinstance(item, dict) and item.get("@type") == "type.googleapis.com/google.rpc.RetryInfo"
                                              and isinstance(item.get("retryDelay"), str)), "")
                                if re.fullmatch(r"\d+(?:\.\d+)?s", delay):
                                    hint = float(delay[:-1])
                            except (OSError, http.client.HTTPException, *SCRIPT_PASS_ERRORS):
                                pass
                        delay = max(5, hint or 0)
                        if delay <= GEMINI_MAX_RETRY_DELAY:
                            retry_models[model] = time.monotonic() + delay
                    error.close()
                elif isinstance(error, (TimeoutError, ConnectionError, urllib.error.URLError)):
                    retry_models[model] = time.monotonic() + 5
                elif isinstance(error, SCRIPT_PASS_ERRORS):
                    validation_feedback = str(error)[:300]
                    retry_models[model] = time.monotonic()
                if isinstance(error, urllib.error.HTTPError):
                    detail = ": response schema rejected" if schema_error else ""
                    reason = f"HTTP {error.code}{detail}"
                else:
                    reason = script_error_detail(error)
                print(f"[Warn] {model} {pass_name} failed ({reason}).", flush=True)
                failures[model] = reason
                last_error = error
        if attempt or not retry_models:
            break
        models = {model: ready_at for model, ready_at in sorted(retry_models.items(), key=lambda row: row[1])
                  if ready_at < deadline}
        if not models:
            break
        print(f"Retrying Gemini for {pass_name} after a temporary failure or invalid response.", flush=True)
    details = " | ".join(f"{model}: {error}" for model, error in failures.items())
    raise RuntimeError(f"Gemini could not produce a valid script pass ({details})") from last_error


def script_error_detail(error, limit=240):
    detail = " ".join(str(error).split())
    return f"{type(error).__name__}: {detail}"[:limit] if detail else type(error).__name__


class OpenAIScriptError(RuntimeError):
    pass


def ask_openai(key, model, prompt, validator, *, timeout, max_output_tokens):
    request_timeout = min(OPENAI_REQUEST_TIMEOUT, timeout)
    request = urllib.request.Request(
        "https://api.openai.com/v1/responses",
        data=json.dumps({
            "model": model,
            "input": prompt,
            "reasoning": {"effort": "low"},
            "text": {"format": {"type": "json_object"}},
            "max_output_tokens": max_output_tokens,
            "store": False,
        }).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        usage_row = cost.text_attempt("OpenAI", model)
        with urllib.request.urlopen(request, timeout=request_timeout) as response:
            payload = json.load(response)
        usage = payload.get("usage") or {}
        usage = usage if isinstance(usage, dict) else {}
        cost.tokens(usage_row, usage.get("input_tokens"), usage.get("output_tokens"), prompt=prompt)
        print(f"{model} tokens: {usage.get('input_tokens', 0)} input, {usage.get('output_tokens', 0)} output.")
        if payload.get("status") != "completed":
            incomplete = payload.get("incomplete_details")
            reason = incomplete.get("reason") if isinstance(incomplete, dict) else ""
            detail = f" ({reason[:80]})" if isinstance(reason, str) and reason else ""
            raise ValueError(f"OpenAI response status {payload.get('status')!r}{detail}")
        answer = "".join(
            part["text"]
            for item in payload["output"] if item["type"] == "message"
            for part in item["content"] if part["type"] == "output_text"
        )
        cost.tokens(usage_row, answer=answer)
        result = json.loads(answer)
        validator(result)
        return result
    except TimeoutError:
        raise OpenAIScriptError(f"request timed out (limit: {request_timeout}s)") from None
    except urllib.error.HTTPError as error:
        reason = f"HTTP {error.code}"
        with error:
            try:
                code = json.load(error)["error"]["code"]
                if isinstance(code, str) and re.fullmatch(r"[a-zA-Z0-9_]{1,80}", code):
                    reason += f" ({code})"
            except (OSError, http.client.HTTPException, *SCRIPT_PASS_ERRORS):
                pass
        raise OpenAIScriptError(reason) from None
    except (OSError, http.client.HTTPException, *SCRIPT_PASS_ERRORS) as error:
        raise OpenAIScriptError(f"request or response validation failed ({script_error_detail(error)})") from None


def advisory_fallback():
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not gemini_key and not openai_key:
        return None

    def request(prompt, validate, timeout):
        deadline = time.monotonic() + timeout
        failures = []
        if gemini_key:
            try:
                return ask_gemini(prompt, validate, api_key=gemini_key, timeout=min(timeout, 40 if openai_key else 75),
                                  stage="editorial_advisory", schema=SUGGESTIONS_SCHEMA, return_model=True)
            except RuntimeError as error:
                failures.append(f"Gemini: {str(error)[:350]}")
        remaining = deadline - time.monotonic()
        if openai_key and remaining > 5:
            try:
                response = ask_openai(openai_key, OPENAI_SCRIPT_MODEL, prompt, validate, timeout=remaining,
                                      max_output_tokens=4200)
                return response, OPENAI_SCRIPT_MODEL
            except OpenAIScriptError as error:
                failures.append(f"OpenAI: {error}")
        raise RuntimeError("; ".join(failures) or "Advisory fallback ran out of time")

    return request
