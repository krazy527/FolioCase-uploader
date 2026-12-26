"""Bind a verified TakeLab scene to the native Long's voice and cut plan."""

from pathlib import Path
import shutil

from foliocase.audio import mastering, takelab_mix
from foliocase.publishing.production_review import TAKELAB_SELECTION
from foliocase.services.drive_utils import read_json, upsert_json
from foliocase.trials import takelab, takelab_assemble, takelab_motion
from foliocase.video.media_tools import ffmpeg
from foliocase.video.motion import takelab_assembly as media


class ExportedScene(Exception):
    """Stop the Long after the selected Drive Preview scene has been captured."""


def paced_voice(source, target, pace):
    ffmpeg("-nostdin", "-xerror", "-i", str(source), "-map", "0:a:0", "-af", f"atempo={pace:.6f}",
           "-ar", str(takelab.SAMPLE_RATE), "-ac", "2", "-c:a", "pcm_s16le", str(target))
    return target


class SceneExport:
    def __init__(self, episode, scene_id):
        validate_scene_id(episode, scene_id)
        self.episode = episode
        self.scene_id = scene_id

    def capture(self, work_dir, scene_id, voice, picture, plan, fps, tempo):
        if scene_id != self.scene_id:
            return
        paced = paced_voice(voice, Path(work_dir) / "takeLab-source-voice.wav", tempo)
        bundle = takelab.export_scene(self.episode, scene_id, paced, picture, native_plan=plan, native_fps=fps,
                                     preview_tempo=round(tempo, 6))
        raise ExportedScene(bundle)


def validate_scene_id(episode, scene_id):
    scenes = [row for row in episode["script"]["scenes"] if row.get("scene_id") == scene_id]
    if type(scene_id) is not int or len(scenes) != 1:
        raise ValueError("Select one existing scene number in the buffered episode.")
    return scenes[0]


def check_selection(drive, folder, episode):
    latest = read_json(drive, "episode.json", folder)
    upload = latest.get("youtube_upload") or {}
    if (upload.get("youtube_video_id") or upload.get("approved_preview_sha256")
            or upload.get("short_status") in {"uploaded", "failed"}):
        raise ValueError("The episode's release started while preparing this preview.")
    if any(latest.get(key) != episode.get(key)
           for key in ("episode_id", "script", "creator_edit_id", "video_style", TAKELAB_SELECTION)):
        raise ValueError("The buffered episode or its TakeLab selection changed during rendering.")
    return latest


def save_selection(drive, folder, episode, selected):
    latest = check_selection(drive, folder, episode)
    if selected is None:
        latest.pop(TAKELAB_SELECTION, None)
    else:
        latest[TAKELAB_SELECTION] = selected
    upsert_json(drive, "episode.json", latest, folder)


def verify_final_audio(checks):
    for name in ("episode.mp4", "short.mp4"):
        loudness = checks[name].get("integrated_lufs")
        peak = checks[name].get("true_peak_dbtp")
        if loudness is None or peak is None or not mastering.within_target(loudness, peak):
            raise ValueError(f"{name} failed final TakeLab Preview audio QC ({loudness} LUFS, {peak} dBTP).")


def verify_final_preview(checks):
    verify_final_audio(checks)
    for name in ("episode.mp4", "short.mp4"):
        for field, label in (("black_intervals_seconds", "black picture"), ("silence_intervals_seconds", "silence")):
            if intervals := checks[name].get(field):
                raise ValueError(f"{name} failed final TakeLab Preview QC. Unexpected {label} at {intervals} seconds.")


class SceneDelivery:
    def __init__(self, episode, receipt_path):
        path = Path(receipt_path).resolve()
        if path.name != "receipt.json" or path.parent.parent.name != "assembly":
            raise ValueError("Select the Phase 5 assembly receipt.json inside its private motion revision.")
        receipt_sha = takelab.sha256(path)
        delivery = takelab.read_json(path)
        request = delivery["request"]
        if request.get("version") != takelab_assemble.VERSION or path.parent.name != takelab.fingerprint(request)[:24]:
            raise ValueError("TakeLab delivery path does not match its assembly revision.")
        takelab_assemble.verify_result(path.parent, request)
        motion = path.parents[2]
        assembly = takelab_motion.assembly_input(motion / "plan.json")
        if takelab.sha256(assembly) != request["assembly_sha256"]:
            raise ValueError("The TakeLab shot approvals changed after assembly.")
        mixes = [item for item in (motion / "audio").glob("*/mix.json") if takelab.sha256(item) == request["mix_sha256"]]
        if len(mixes) != 1:
            raise ValueError("Keep the exact Phase 4 mix receipt with the TakeLab delivery.")
        assembly_data, _, _ = takelab_assemble.locked_inputs(assembly, mixes[0])
        bundle = takelab.bundle_plan(motion.parents[1])
        source = bundle["source"]
        self.scene_id = source["scene_id"]
        if (source.get("episode_id") != episode["episode_id"] or "drive_preview_tempo" not in source
                or source["scene_sha256"] != takelab.fingerprint(validate_scene_id(episode, self.scene_id))):
            raise ValueError("The delivery must come from the current buffered scene's M2 TakeLab source export.")
        if delivery.get("scene_frames") != assembly_data["frames"]:
            raise ValueError("The Phase 5 scene length disagrees with the approved assembly.")
        self.source = source
        self.frames = assembly_data["frames"]
        self.detail_motion = any(shot.get("tier") == "narration_detail" for shot in assembly_data["shots"])
        self.picture = path.with_name(takelab_assemble.MAIN_FILE)
        media.locked_video(self.picture, delivery["picture"]["frames"])
        self.foley = mixes[0].with_name("foley.wav") if any("foley" in shot for shot in assembly_data["shots"]) else None
        self.foley_windows = [(row["start_frame"] / takelab.FPS, row["end_frame"] / takelab.FPS, row["foley_replaces"])
                              for row in assembly_data["shots"] if "foley" in row and row.get("foley_replaces")]
        self.foley_sha256 = takelab.read_json(mixes[0])["files"]["foley.wav"]["sha256"] if self.foley else None
        self.provenance = {"scene_id": self.scene_id, "source_revision": bundle["revision"],
                           "delivery_receipt_sha256": receipt_sha, "assembly_sha256": request["assembly_sha256"],
                           "mix_sha256": request["mix_sha256"], "picture_sha256": delivery["files"][self.picture.name]["sha256"],
                           "foley_sha256": self.foley_sha256}
        warnings = []
        for shot in takelab.read_json(motion / "plan.json")["shots"]:
            if shot.get("creator_review"):
                warnings.append(f"{shot['shot']} keyframe - {shot['creator_review']}")
            animation = motion / shot["shot"] / "animate" / "creator-review.json"
            if animation.is_file():
                choice = takelab.read_json(animation)
                warnings.append(f"{shot['shot']} animation take {choice['attempt']} - check {choice['reason']} and identity")
            for pending in sorted((motion / shot["shot"]).rglob("pending-review.json")):
                warnings.append(f"{shot['shot']} {takelab.read_json(pending)['stage']} - Gemini unavailable")
        if warnings:
            self.provenance["creator_review"] = warnings
        if takelab.sha256(path) != receipt_sha:
            raise ValueError("The TakeLab receipt changed during preview intake.")
        self.used = False

    def scene_media(self, work_dir, scene_id, voice, plan, fps, tempo):
        if scene_id != self.scene_id:
            return {}
        source = self.source
        frames, _ = takelab.map_native_shots(plan, fps, scene_id)
        if (source["native_fps"] != fps or source["drive_preview_tempo"] != round(tempo, 6)
                or frames != self.frames or source["native_plan_sha256"] != takelab.fingerprint(plan)):
            raise ValueError("The buffered scene's timing or shot plan changed. Export it again before using TakeLab.")
        paced = paced_voice(voice, Path(work_dir) / "takeLab-check-voice.wav", tempo)
        if takelab.sha256(paced) != source["voice_sha256"]:
            raise ValueError("The buffered scene's paced narration changed. Export it again before using TakeLab.")
        picture = Path(work_dir) / "takeLab-preview-input.mp4"
        self.copy_locked(self.picture, picture, self.provenance["picture_sha256"])
        options = {"scene_picture": picture, "scene_picture_frames": frames}
        if self.detail_motion and fps != takelab.FPS:
            options["scene_picture_interpolate"] = True
        if self.foley:
            foley = Path(work_dir) / "takeLab-foley-input.wav"
            self.copy_locked(self.foley, foley, self.foley_sha256)
            takelab_mix.verify_wav(foley, "pcm_f32le", frames * takelab.SAMPLES_PER_FRAME)
            options["scene_foley"] = foley
        self.used = True
        return options

    @staticmethod
    def copy_locked(source, target, digest):
        shutil.copyfile(source, target)
        if takelab.sha256(target) != digest:
            raise ValueError(f"TakeLab input changed before preview rendering. {source.name}")
