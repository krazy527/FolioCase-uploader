"""Persist reusable outline and writing checkpoints."""

from copy import deepcopy
import hashlib
import os

from foliocase.services import cost_receipt as cost
from foliocase.drafting.draft_models import (
    GEMINI_PASS_TIMEOUT, OPENAI_SCRIPT_MODEL, OpenAIScriptError, SCRIPT_PASS_ERRORS, SCRIPT_PROGRESS_FILE,
    ask_gemini, ask_openai, script_error_detail,
)
from foliocase.services.drive_utils import read_json, upsert_json
from foliocase.services.model_endpoints import ModelUnavailable, NVIDIA_TEXT_MODEL, ask_nvidia


class ScriptProgress:
    def __init__(self, service, folder_id, *, trial=False):
        self.service = service
        self.folder_id = folder_id
        self.trial = trial
        self.gemini_cooldowns = {}
        self.key = "" if trial else os.environ.get("OPENAI_API_KEY", "").strip()
        try:
            self.state = read_json(service, SCRIPT_PROGRESS_FILE, folder_id) if folder_id else {"passes": {}}
        except FileNotFoundError:
            self.state = {"passes": {}}
        self.interrupted_openai = self.state.get("openai_pending")
        if not trial and self.interrupted_openai:
            print("[Warn] A previous OpenAI pass did not reach Drive. Using Gemini for unfinished passes.")
            self.use_gemini()

    def save(self):
        if self.folder_id:
            upsert_json(self.service, SCRIPT_PROGRESS_FILE, self.state, self.folder_id)

    def use_gemini(self):
        self.state["gemini_only"] = True
        self.state.pop("openai_pending", None)
        self.save()

    def run(self, stage, prompt, validator, *, model=OPENAI_SCRIPT_MODEL, timeout=GEMINI_PASS_TIMEOUT,
            max_output_tokens=9500, prompt_additions=(), gemini_outline=False, reuse_saved=True, gemini_schema=None):
        fingerprint = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        compatible_fingerprints = {fingerprint}
        # New editorial guidance can reuse responses already paid for and validated.
        for addition in prompt_additions:
            prompt += "\n" + addition
            fingerprint = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
            compatible_fingerprints.add(fingerprint)
        cached = self.state["passes"].get(stage)
        if reuse_saved and cached and cached["prompt_sha256"] in compatible_fingerprints:
            try:
                result = deepcopy(cached["result"])
                validator(result)
            except SCRIPT_PASS_ERRORS as error:
                print(f"[Warn] Saved script pass {stage} is invalid ({script_error_detail(error)}). Retrying the pass.")
                if not self.trial:
                    self.use_gemini()
            else:
                cost.cache_hit("text")
                print(f"Reusing saved script pass: {stage}.")
                return result

        if self.trial:
            key = os.environ.get("NVIDIA_API_KEY", "").strip()
            text_model = os.environ.get("NVIDIA_TRIAL_TEXT_MODEL", "").strip() or NVIDIA_TEXT_MODEL
            interrupted = self.state.get("text_provider_pending")
            if key and interrupted != stage:
                self.state["text_provider_pending"] = stage
                self.save()
                try:
                    result = ask_nvidia(key, text_model, prompt, validator,
                                        timeout=min(150, timeout), max_tokens=max_output_tokens)
                except ModelUnavailable as error:
                    print(f"[Warn] {text_model} failed for {stage}: {error}.", flush=True)
                    self.state.pop("text_provider_pending", None)
                    self.save()
                else:
                    self.state.pop("text_provider_pending", None)
                    print(f"{stage}: {text_model}.", flush=True)
                    return self.record(stage, fingerprint, result, provider=text_model)

        # A writing failure must not lock independent blocker verification to Gemini.
        independent_check = stage == "editorial_blocker_verification" and self.interrupted_openai != stage
        if self.key and (independent_check or not self.state.get("gemini_only")):
            # Persist the attempt before calling OpenAI in case the process dies before saving its answer.
            self.state["openai_pending"] = stage
            self.save()
            try:
                result = ask_openai(self.key, model, prompt, validator, timeout=timeout,
                                    max_output_tokens=max_output_tokens)
            except OpenAIScriptError as error:
                print(f"[Warn] {model} could not complete {stage}: {error}. Continuing with Gemini.")
                self.use_gemini()
            else:
                self.state.pop("openai_pending")
                return self.record(stage, fingerprint, result)

        if stage == "outline" and not (gemini_outline or self.trial):
            return None
        try:
            if self.trial:
                key = os.environ.get("GEMINI_TRIAL_API_KEY", "").strip()
                if not key:
                    raise RuntimeError("Trial text needs an available NVIDIA_API_KEY or GEMINI_TRIAL_API_KEY.")
                result = ask_gemini(prompt, validator, timeout=timeout, api_key=key, stage=stage, schema=gemini_schema,
                                    model_cooldowns=self.gemini_cooldowns)
            else:
                result = ask_gemini(prompt, validator, timeout=timeout, stage=stage, schema=gemini_schema,
                                    model_cooldowns=self.gemini_cooldowns)
        except RuntimeError:
            if stage != "outline":
                raise
            print("[Warn] Gemini outline unavailable. Using the fallback plan for both script passes.", flush=True)
            return None
        self.state["gemini_only"] = True
        self.state.pop("text_provider_pending", None)
        return self.record(stage, fingerprint, result)

    def record(self, stage, fingerprint, result, *, provider=None):
        self.state["passes"][stage] = {"prompt_sha256": fingerprint, "result": deepcopy(result)}
        if provider:
            self.state["passes"][stage]["provider"] = provider
        self.save()
        return result
