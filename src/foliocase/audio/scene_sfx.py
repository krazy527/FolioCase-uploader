"""Plan sparse sound effects and cache their audio and provenance in Drive."""
import http.client
import re
import subprocess
import unicodedata
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from googleapiclient.errors import HttpError

from foliocase.video.caption_timing import measured_sentence_start, speech_sentences
from foliocase.services.drive_utils import download_file, get_or_create_folder, list_files_in_folder, read_json, upsert_bytes, upsert_json
from foliocase.artwork.scene_direction import scene_tension
from foliocase.audio import custom_sfx
from foliocase.audio.scene_sfx_synth import RECIPES, synthesize_effect


MAX_SCENE_EFFECTS = 4
MIN_EFFECT_SPACING = 26
MAX_SOURCE_BYTES = 10_000_000
CACHE_REVISION = 2
USER_AGENT = "FolioCase/1.0 (https://github.com/krazy527/FolioCase-uploader)"
CACHE_ERRORS = (HttpError, http.client.HTTPException, OSError, ValueError, subprocess.SubprocessError)


@dataclass(frozen=True)
class Recording:
    file: str
    upload_path: str
    creator: str
    description: str
    ambient: bool = False
    license: str = "CC0-1.0"

    @property
    def url(self):
        return f"https://upload.wikimedia.org/wikipedia/commons/{self.upload_path}/{self.file}"


RECORDINGS = {
    "doorbell": Recording("Sound_Effect_-_Door_Bell.ogg", "3/34", "Amada44", "a doorbell ringing"),
    "rain": Recording("Rain_clip.theora.ogv", "8/81", "PB", "rain in the scene", ambient=True),
    "wind": Recording("Joseph_SARDIN_-_Vent.ogg", "b/be", "Joseph Sardin", "wind in the scene", ambient=True),
    "steam_whistle": Recording(
        "Parovoz_sound.ogg", "c/c6", "Alex Alex Lep", "a steam locomotive whistle", license="PD-self",
    ),
}
EDITORIAL_EFFECTS = {
    "whoosh_transition": ("chapter",),
    "riser_tension": ("tension", "hook"),
    "boom_impact": ("reveal", "hook"),
    "horror_sting": ("reveal", "hook"),
    "heartbeat_low": ("tension",),
}
FOLEY_EFFECTS = frozenset({
    "paper_flip", "keyboard_typing", "clock_tick", "camera_shutter", "phone_vibrate",
    "door_close", "drawer_slide", "light_switch", "page_rustle", "footsteps",
})
AMBIENCE = frozenset({"rain", "wind", "room_tone", "ceiling_fan", "street_bed", "food_sizzle"})
TRANSITIONS = frozenset({"whoosh_transition", "reverse_cymbal"})
ACCENTS = frozenset(EDITORIAL_EFFECTS) - TRANSITIONS
ACTION_EFFECTS = frozenset(RECIPES) | RECORDINGS.keys()
ACTION_EFFECTS -= AMBIENCE | TRANSITIONS | ACCENTS
BEAT_PRIORITY = {"reveal": 0, "hook": 1, "action": 2, "tension": 3, "chapter": 4}


def sfx_prompt(*, story_first=False):
    if story_first:
        actions = ", ".join(sorted(ACTION_EFFECTS - {"ear_ring"}))  # the mixer adds the ring after a climax
        beds = ", ".join(sorted(AMBIENCE))
        return (
            f"In cinematic beats, use sfx_triggers sparingly. Action sounds: {actions}. "
            f"Ambience options: {beds}. Add a cue only when the named action is actually audible "
            "in the story. Copy a unique short spoken anchor at the action and choose the cue's "
            "duration. Keep one foreground sound at a time. Reserve an accent for an earned turn, "
            "and let important words and quiet reactions have space. For supernatural fiction, use "
            "ghost_whisper or ghost_growl only when the story describes an audible presence. "
            "Save horror_sting for a sudden reveal. Give the two to four sounds the story depends on "
            "priority story, anchored on the last word of a sentence, so the narrator pauses for them."
        )

    actions = ", ".join(sorted(FOLEY_EFFECTS | RECORDINGS.keys()))
    editorial = ", ".join(f"{kind} for {' or '.join(beats)}" for kind, beats in EDITORIAL_EFFECTS.items())
    return (
        "For at most two important scenes in this half, optionally include an sfx object with kind, beat "
        "and anchor. Copy the first 4-8 words of the exact sentence where the moment starts into anchor. "
        "That sentence may occur anywhere in the scene. Use beat=action only for audible activity or atmosphere "
        f"actually described: {actions}. In supernatural fiction, ghost_whisper and ghost_growl can mark an audible presence. "
        f"Reserve editorial accents for the real narrative turn: {editorial}. "
        "paper_flip can also mark a chapter boundary. A chapter cue belongs at the first sentence of the "
        "incoming chapter. A hook cue belongs only before the bumper in Scene 1. Use silence elsewhere. "
        "Keep directions and sound names out of the spoken text."
    )


def anchor_words(text):
    return [
        word for token in unicodedata.normalize("NFKC", text).casefold().split()
        if (word := "".join(char for char in token if char.isalnum() or unicodedata.category(char).startswith("M")))
    ]


def sfx_anchor_sentence(sentences, anchor, *, legacy=False):
    if not isinstance(anchor, str):
        return None
    words = anchor_words(anchor)
    if not 4 <= len(words) <= 8:
        return None
    matches = [index for index, sentence in enumerate(sentences) if anchor_words(sentence)[:len(words)] == words]
    if len(matches) == 1 and (not legacy or matches[0] == 0):
        return matches[0]
    return None


def sfx_anchor_index(narration, cue):
    if not isinstance(cue, dict):
        return None
    legacy = "anchor" not in cue
    return sfx_anchor_sentence(speech_sentences(narration), cue.get("opening" if legacy else "anchor"), legacy=legacy)


def inferred_sfx(scene):
    """Decorate an existing narrative turn without inventing a literal sound."""
    cues = scene.get("line_delivery")
    lines = [cue for cue in cues if isinstance(cue, dict)] if isinstance(cues, list) else []
    reveal = next((cue for cue in lines if cue.get("tone") == "reveal"), None)
    if reveal:
        return {"kind": "boom_impact", "beat": "reveal", "anchor": reveal.get("start")}
    if scene.get("emotion") == "reveal" and scene_tension(scene) >= 4 and scene.get("visual_anchor"):
        return {"kind": "boom_impact", "beat": "reveal", "anchor": scene["visual_anchor"]}
    if scene_tension(scene) >= 4:
        tense = next((cue for cue in lines if cue.get("tone") == "tense"), None)
        if tense:
            return {"kind": "riser_tension", "beat": "tension", "anchor": tense.get("start")}
    return None


def plan_scene_sound(scene, duration, pauses, *, cursor, chapter_open=False, page_turn=False,
                     page_turn_end=False, hook_cut=None, resumed=None, sentence_starts=None):
    auto = "sfx" not in scene
    cue = inferred_sfx(scene) if auto else scene["sfx"]
    if cue is None or cue is False:
        return None
    row = {"scene_id": scene["scene_id"], "origin": "inferred" if auto else "script"}
    if not isinstance(cue, dict) or not isinstance(cue.get("kind"), str):
        if isinstance(cue, dict) and cue.get("disabled_reason") == "editorial_revision":
            return {**row, "status": "skipped", "reason": "editorial revision needs a new sound anchor"}
        return {**row, "status": "skipped", "reason": "invalid cue"}
    kind = cue["kind"]
    legacy = "anchor" not in cue and "opening" in cue
    beat = "action" if legacy else cue.get("beat")
    row.update(kind=kind, beat=beat)
    allowed = EDITORIAL_EFFECTS.get(kind, ())
    if kind in ACTION_EFFECTS or kind in AMBIENCE:
        allowed = ("action", "chapter") if kind == "paper_flip" else ("action",)
    if beat not in allowed:
        return {**row, "status": "skipped", "reason": "effect does not match the beat"}

    sentences = speech_sentences(scene["narration"])
    row["anchor"] = cue.get("opening" if legacy else "anchor")
    index = sfx_anchor_sentence(sentences, row["anchor"], legacy=legacy)
    if index is None:
        return {**row, "status": "skipped", "reason": "anchor changed or matches multiple sentences"}
    if beat == "chapter" and (not chapter_open or scene["scene_id"] == 1 or index):
        return {**row, "status": "skipped", "reason": "anchor is outside the chapter boundary"}
    hook_sentences = scene.get("hook_sentence_count")
    if type(hook_sentences) is not int or hook_sentences < 1:
        hook_sentences = 2
    if beat == "hook" and (scene["scene_id"] != 1 or index >= hook_sentences):
        return {**row, "status": "skipped", "reason": "anchor is outside the cold open"}
    recording = RECORDINGS.get(kind)
    boundary = index + (legacy and not (recording and recording.ambient))
    offset = (measured_sentence_start(sentences, boundary, duration, pauses) if sentence_starts is None
              else sentence_starts.get(boundary))
    if offset is None:
        return {**row, "status": "skipped", "reason": "no reliable narration pause at the anchor"}
    if page_turn and (beat == "chapter" or offset < .35 or kind == "paper_flip" and index == 0):
        return {**row, "status": "skipped", "reason": "built-in chapter page turn already plays here"}
    if beat == "hook" and hook_cut is not None and offset >= hook_cut:
        return {**row, "status": "skipped", "reason": "anchor falls after the bumper"}
    limit = duration - offset - (.24 if page_turn_end else 0)
    start = cursor + offset
    if hook_cut is not None:
        if offset >= hook_cut:
            start = resumed + offset - hook_cut
        else:
            limit = min(limit, hook_cut - offset)
    limit = min(3.2 if recording and recording.ambient else 2.6, limit)
    if limit < .15:
        return {**row, "status": "skipped", "reason": "effect would run into a cut or bumper"}
    return {**row, "status": "planned", "start": start, "limit": limit, "sentence": boundary + 1}


def replace_stock_foley(cue, windows, playback_time):
    """Replace a timed stock cue only where an approved shot explicitly provides that effect."""
    if (not windows or cue.get("status") != "planned" or cue.get("origin") == "authored"
            or cue.get("priority") in {"story", "ambience"} or cue.get("category") in {"ambience", "transition"}
            or cue.get("kind") in AMBIENCE | TRANSITIONS):
        return
    start = cue.get("start_seconds", cue.get("start"))
    if start is not None and any(cue.get("kind") in kinds and playback_time(left) <= start < playback_time(right, ending=True)
                                 for left, right, kinds in windows):
        cue.update(status="skipped", reason="replaced by reviewed TakeLab Foley for this shot")


def select_scene_sounds(rows, cache):
    """Spend the episode budget on the clearest turns, then return them in playback order."""
    planned = sorted(
        (row for row in rows if row["status"] == "planned"),
        key=lambda row: (row["origin"] == "inferred", BEAT_PRIORITY[row["beat"]], row["start"]),
    )
    effects = []
    kinds = set()
    for row in planned:
        start = row.pop("start")
        limit = row.pop("limit")
        if len(effects) >= MAX_SCENE_EFFECTS:
            reason = "episode effect budget reached"
        elif any(abs(start - used_at) < MIN_EFFECT_SPACING for _, used_at, _ in effects):
            reason = "too close to another selected effect"
        elif row["kind"] in kinds:
            reason = "effect already used in this episode"
        else:
            loaded = cache.get(row["kind"]) if cache is not None else None
            if loaded is not None:
                path, length = loaded
                length = min(length, limit)
                effects.append((path, start, length))
                kinds.add(row["kind"])
                row.update(status="used", start_seconds=round(start, 3), duration_seconds=round(length, 3),
                           provenance=getattr(cache, "provenance", {}).get(row["kind"], {}))
                continue
            reason = "sound asset unavailable"
        row.update(status="skipped", reason=reason)
    return sorted(effects, key=lambda effect: effect[1])


def audio_length(path):
    result = subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        timeout=10, text=True,
    )
    return float(result.strip())


def audio_info(path, filters):
    return subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-i", str(path), "-map", "0:a:0",
         "-af", filters, "-f", "null", "-"],
        timeout=20, check=True, capture_output=True, text=True,
    ).stderr


def silence_ranges(path, *, noise=-38, minimum=.15):
    log = audio_info(path, f"silencedetect=n={noise}dB:d={minimum}")
    return [(float(start), float(end)) for start, end in
            re.findall(r"silence_start: ([\d.]+).*?silence_end: ([\d.]+)", log, re.DOTALL)]


def leading_silence(path, noise):
    spans = silence_ranges(path, noise=noise, minimum=.35)
    return spans[0][1] if spans and spans[0][0] <= .025 else 0.0


def fetch_recording(recording, raw_path):
    request = urllib.request.Request(recording.url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=12) as response:
        if int(response.headers.get("Content-Length") or 0) > MAX_SOURCE_BYTES:
            raise ValueError("Source exceeds download cap")
        data = response.read(MAX_SOURCE_BYTES + 1)
    if not data or len(data) > MAX_SOURCE_BYTES:
        raise ValueError("Invalid source size")
    raw_path.write_bytes(data)


def trim_recording(recording, raw_path, path):
    start = max(0, leading_silence(raw_path, -53 if recording.ambient else -47) - .08)
    limit = 10 if recording.ambient else 5
    filters = f"atrim=start={start:.3f}:duration={limit},asetpts=PTS-STARTPTS"
    log = audio_info(raw_path, f"{filters},volumedetect")
    peak = re.search(r"max_volume: (-?[\d.]+) dB", log)
    if not peak or float(peak[1]) < -62:
        raise ValueError("No usable sound after trimming")
    gain = min(10, (-23 if recording.ambient else -18) - float(peak[1]))
    subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(raw_path),
         "-map", "0:a:0", "-af", f"{filters},highpass=f=65,volume={gain:.2f}dB",
         "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(path)],
        timeout=20, check=True,
    )
    return start


def normalize_sound(raw_path, path, seconds):
    """Trim leading silence, cap the length and level a downloaded or generated custom sound."""
    start = max(0, leading_silence(raw_path, -47) - .05)
    filters = f"atrim=start={start:.3f}:duration={min(8.0, seconds + 1.5):.2f},asetpts=PTS-STARTPTS"
    log = audio_info(raw_path, f"{filters},volumedetect")
    peak = re.search(r"max_volume: (-?[\d.]+) dB", log)
    if not peak or float(peak[1]) < -62:
        raise ValueError("No usable sound after trimming")
    gain = min(18, -18 - float(peak[1]))
    subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(raw_path),
         "-map", "0:a:0", "-af", f"{filters},highpass=f=45,volume={gain:.2f}dB,afade=t=out:start_time={max(0, seconds - .05):.2f}:duration=0.25",
         "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(path)],
        timeout=30, check=True,
    )
    return start


def sound_key(kind, prompt=None):
    """Provenance key: the kind for built-in sounds, kind and description for custom ones."""
    return f"{kind}|{prompt}" if prompt else kind


class SceneSoundCache:
    def __init__(self, drive, state_id, work_dir, *, allow_paid=False):
        self.drive = drive
        self.state_id = state_id
        self.work_dir = Path(work_dir)
        self.folder = None
        self.files = None if drive is not None else {}
        self.local = {}
        self.provenance = {}
        self.allow_paid = allow_paid

    def get(self, kind):
        if kind not in self.local:
            self.local[kind] = self._load(kind)
        return self.local[kind]

    def get_custom(self, kind, *, prompt, duration_ms=None, source="auto"):
        """Resolve a described sound: Drive cache, built-in sound, Freesound CC0, then paid ElevenLabs."""
        key = sound_key(kind, prompt)
        if key not in self.local:
            self.local[key] = self._load_custom(kind, prompt, custom_sfx.target_seconds(duration_ms), source)
        return self.local[key]

    def _drive_files(self):
        if self.files is None:
            try:
                self.folder = get_or_create_folder(self.drive, "sfx_library", self.state_id)
                self.files = list_files_in_folder(self.drive, self.folder)
            except CACHE_ERRORS as error:
                print(f"[Warn] SFX Drive cache unavailable ({type(error).__name__}).")
                self.files = {}
        return self.files

    def _load_custom(self, kind, prompt, seconds, source):
        key = sound_key(kind, prompt)
        if source == "auto" and (kind in RECIPES or kind in RECORDINGS):
            loaded = self.get(kind)
            if loaded:
                self.provenance[key] = self.provenance.get(kind, {})
                return loaded
        name = custom_sfx.cache_name(kind, prompt, seconds)
        path = self.work_dir / f"{name}.wav"
        files = self._drive_files()
        if files and path.name in files and f"{name}.json" in files:
            try:
                download_file(self.drive, files[path.name], str(path))
                length = audio_length(path)
                if .15 <= length <= 10.1:
                    self.provenance[key] = read_json(self.drive, f"{name}.json", self.folder)
                    return str(path), length
            except CACHE_ERRORS as error:
                print(f"[Warn] Cached custom sound {kind} unavailable ({type(error).__name__}).")
        reasons = []
        for provider in custom_sfx.providers(source, allow_paid=self.allow_paid):
            raw_path = path.with_suffix(".source")
            try:
                data, provenance = custom_sfx.fetch(provider, prompt, seconds)
                raw_path.write_bytes(data)
                start = normalize_sound(raw_path, path, seconds)
                length = audio_length(path)
                if not .15 <= length <= 10.1:
                    raise ValueError("Invalid trimmed duration")
            except (*custom_sfx.PROVIDER_ERRORS, *CACHE_ERRORS) as error:
                reasons.append(f"{provider}: {error}")
                continue
            provenance = {**provenance, "kind": kind, "prompt": prompt, "category": "custom",
                          "clip_start_seconds": round(start, 3), "duration_seconds": round(length, 3)}
            self.provenance[key] = provenance
            if self.folder:
                try:
                    upsert_bytes(self.drive, path.name, path.read_bytes(), "audio/wav", self.folder)
                    upsert_json(self.drive, f"{name}.json", provenance, self.folder)
                except CACHE_ERRORS as error:
                    print(f"[Warn] Custom sound {kind} could not be saved to Drive ({type(error).__name__}).")
            return str(path), length
        if not reasons:
            reasons.append("paid generation is off for this run" if source == "elevenlabs" else "no provider configured")
        print(f"[Warn] Custom sound {kind} skipped ({'; '.join(reasons)}).", flush=True)
        self.provenance[key] = {"kind": kind, "prompt": prompt, "skipped": "; ".join(reasons)[:300]}
        return None

    def _load(self, kind):
        recording = RECORDINGS.get(kind)
        name = f"{kind}_v{CACHE_REVISION}"
        path = self.work_dir / f"{name}.wav"
        if recording:
            self._drive_files()
        if recording and self.files and path.name in self.files and f"{name}.json" in self.files:
            try:
                download_file(self.drive, self.files[path.name], str(path))
                length = audio_length(path)
                if .15 <= length <= 10.1:
                    self.provenance[kind] = read_json(self.drive, f"{name}.json", self.folder)
                    return str(path), length
            except CACHE_ERRORS as error:
                print(f"[Warn] Cached {kind} unavailable ({type(error).__name__}). Fetching again.")
        try:
            if recording:
                raw_path = path.with_suffix(".source")
                fetch_recording(recording, raw_path)
                start = trim_recording(recording, raw_path, path)
                length = audio_length(path)
            else:
                start = 0.0
                length = synthesize_effect(kind, path)
            if not .15 <= length <= 10.1:
                raise ValueError("Invalid trimmed duration")
        except CACHE_ERRORS as error:
            if not recording or kind not in RECIPES:
                print(f"[Warn] SFX {kind} skipped ({type(error).__name__}).")
                return None
            recording, start = None, 0
            length = synthesize_effect(kind, path)
        provenance = {
            "source": f"https://commons.wikimedia.org/wiki/File:{recording.file}" if recording
            else "FolioCase local synthesis (src/scene_sfx_synth.py)",
            "category": ("ambience" if kind in AMBIENCE else "transition" if kind in TRANSITIONS
                         else "accent" if kind in ACCENTS else "action"),
            "intended_use": recording.description if recording else kind.replace("_", " "),
            "creator": recording.creator if recording else "FolioCase",
            "license": recording.license if recording else "Project-generated audio",
            "credit": recording.creator if recording else "FolioCase",
            "clip_start_seconds": round(start, 3), "duration_seconds": round(length, 3),
        }
        self.provenance[kind] = provenance
        if recording and self.folder:
            try:
                upsert_bytes(self.drive, path.name, path.read_bytes(), "audio/wav", self.folder)
                upsert_json(self.drive, f"{name}.json", provenance, self.folder)
            except CACHE_ERRORS as error:
                print(f"[Warn] SFX {kind} could not be saved to Drive ({type(error).__name__}).")
        return str(path), length
