"""Bounded downloads and Drive caching for the starter scene effects."""
import http.client
import re
import subprocess
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from googleapiclient.errors import HttpError

from drive_utils import download_file, get_or_create_folder, list_files_in_folder, upsert_bytes, upsert_json


MAX_SCENE_EFFECTS = 4
MAX_SOURCE_BYTES = 10_000_000
CACHE_REVISION = 1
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


def sfx_prompt():
    choices = ", ".join(f"{kind} ({recording.description})" for kind, recording in RECORDINGS.items())
    return (
        "For at most two scenes in this half, optionally include sfx as an object with kind and opening. "
        f"Allowed kinds: {choices}. "
        "Only set a cue if the opening sentence actually describes that sound, setting, or event. "
        "Copy the first 4–8 words of the opening sentence exactly into opening. "
        "Omit sfx for other scenes, metaphors and abstract explanations. Keep cue directions out of narration."
    )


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


class SceneSoundCache:
    def __init__(self, drive, state_id, work_dir):
        self.drive = drive
        self.state_id = state_id
        self.work_dir = Path(work_dir)
        self.folder = None
        self.files = None
        self.local = {}

    def get(self, kind):
        if kind not in self.local:
            self.local[kind] = self._load(kind)
        return self.local[kind]

    def _load(self, kind):
        recording = RECORDINGS[kind]
        name = f"{kind}_v{CACHE_REVISION}"
        path = self.work_dir / f"{name}.wav"
        if self.files is None:
            try:
                self.folder = get_or_create_folder(self.drive, "sfx_library", self.state_id)
                self.files = list_files_in_folder(self.drive, self.folder)
            except CACHE_ERRORS as error:
                print(f"[Warn] SFX Drive cache unavailable ({type(error).__name__}).")
                self.files = {}
        if path.name in self.files and f"{name}.json" in self.files:
            try:
                download_file(self.drive, self.files[path.name], str(path))
                length = audio_length(path)
                if .15 <= length <= 10.1:
                    return str(path), length
            except CACHE_ERRORS as error:
                print(f"[Warn] Cached {kind} unavailable ({type(error).__name__}). Fetching again.")
        try:
            raw_path = path.with_suffix(".source")
            fetch_recording(recording, raw_path)
            start = trim_recording(recording, raw_path, path)
            length = audio_length(path)
            if not .15 <= length <= 10.1:
                raise ValueError("Invalid trimmed duration")
        except CACHE_ERRORS as error:
            print(f"[Warn] SFX {kind} skipped ({type(error).__name__}).")
            return None
        if self.folder:
            try:
                upsert_bytes(self.drive, path.name, path.read_bytes(), "audio/wav", self.folder)
                upsert_json(self.drive, f"{name}.json", {
                    "source": f"https://commons.wikimedia.org/wiki/File:{recording.file}",
                    "creator": recording.creator, "license": recording.license,
                    "clip_start_seconds": round(start, 3), "duration_seconds": round(length, 3),
                }, self.folder)
            except CACHE_ERRORS as error:
                print(f"[Warn] SFX {kind} could not be saved to Drive ({type(error).__name__}).")
        return str(path), length
