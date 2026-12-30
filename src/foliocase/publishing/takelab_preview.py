"""Bind a verified TakeLab scene to the native Long's voice and cut plan."""

from pathlib import Path
import shutil

from foliocase.audio import mastering, takelab_mix
from foliocase.drafting.story_bible import phrase_hits
from foliocase.publishing.production_review import TAKELAB_SELECTION
from foliocase.services.drive_utils import read_json, upsert_json
from foliocase.trials import takelab, takelab_assemble, takelab_motion, takelab_storyboard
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


def short_source(episode):
    """Give the whole Short its own archive without changing existing Long scene keys."""
    script = episode["script"]
    return {"scene_id": max(scene["scene_id"] for scene in script["scenes"]) + 1,
            "narration": script["scenes"][0]["narration"],
            "script_sha256": takelab.fingerprint(script)}


def animation_shot(scene, intent, narration, cut, *, framing="", legacy=False, storyboard_version=takelab_storyboard.VERSION):
    if not legacy:
        return takelab_storyboard.compile_shot(scene, intent, narration, cut, framing, version=storyboard_version)
    # Rebuild the byte-identical native plan when finishing a saved pre-storyboard delivery.
    intent = intent or {}
    planned = scene.get("shot_plan") or []
    anchor = intent.get("anchor")
    shot = next((row for row in planned if anchor and row.get("anchor") == anchor), None)
    if shot is None and not anchor:
        shot = next((row for row in planned if row.get("anchor") and phrase_hits(narration, row["anchor"])), None)
    shot = shot or {}
    visual_id = intent.get("visual_id") or shot.get("visual_id")
    visual = next((row for row in scene.get("visual_pool") or [] if row.get("visual_id") == visual_id), {})
    prompt = (intent.get("visual_prompt") or visual.get("visual_prompt") or shot.get("visual_prompt")
              or scene.get("visual_prompt") or narration)
    if cut == "short":
        prompt += " Compose for a central portrait crop. Keep the key subject and action in the center third."
    action = shot.get("action") or "Animate the visible subject responding to this beat with a clear movement and settle."
    if shot.get("camera"):
        action += " Camera direction: " + shot["camera"]
    return {"animation_cut": cut, "action": action, "narration_anchor": (anchor or shot.get("anchor") or narration)[:1200],
            "visual_prompt": prompt, "character_ids": intent.get("character_ids") or visual.get("character_ids")
            or shot.get("character_ids") or scene.get("character_ids") or []}


def long_animation_plan(scene, plan, speech, fps, *, script=None, legacy=False, storyboard_version=takelab_storyboard.VERSION):
    rows = []
    scene = takelab_storyboard.story_context(scene, script or {})
    for row in plan["shots"]:
        start, end = row["start_frame"] / fps, row["end_frame"] / fps
        spoken = " ".join(sentence for index, sentence in enumerate(speech.sentences)
                          if speech.starts.get(index, 0) < end and speech.starts.get(index + 1, speech.duration) > start)
        rows.append({**row, "animation": animation_shot(scene, row.get("intent"), spoken or scene["narration"], "long",
                                                        framing=row.get("framing", ""), legacy=legacy,
                                                        storyboard_version=storyboard_version)})
    return {**plan, "shots": rows}


def short_episode(episode):
    return {**episode, "script": {**episode["script"], "scenes": [short_source(episode)]}}


def animated_storyboard_frames(work_dir, picture, plan, fps):
    scene_id = plan["scene_id"]
    _, shots = takelab.map_native_shots(plan, fps, scene_id)
    frames = [(shot["start_frame"] + shot["end_frame"] - 1) // 2 for shot in shots]
    select = "+".join(f"eq(n\\,{frame})" for frame in frames)
    prefix = f"takeLab-scene-{scene_id}-"
    folder = Path(work_dir)
    ffmpeg("-nostdin", "-xerror", "-i", str(picture), "-map", "0:v:0", "-an", "-vf", f"select={select},scale=640:360",
           "-fps_mode", "vfr", "-frames:v", str(len(frames)), "-q:v", "2", "-start_number", "1",
           str(folder / f"{prefix}%03d.jpg"))
    files = [folder / f"{prefix}{index:03d}.jpg" for index in range(1, len(frames) + 1)]
    if not all(path.is_file() for path in files):
        raise ValueError(f"Could not sample the animated storyboard for scene {scene_id}.")
    return files


class EpisodeExport:
    def __init__(self, episode, destination):
        self.episode = episode
        self.destination = destination
        self.bundles = {}
        self.full_animation = True

    def capture_scene(self, work_dir, scene_id, voice, plan, fps, tempo):
        paced = paced_voice(voice, Path(work_dir) / f"takeLab-source-voice-{scene_id}.wav", tempo)
        bundle = takelab.export_scene(self.episode, scene_id, paced, None, native_plan=plan, native_fps=fps,
                                     preview_tempo=round(tempo, 6), animation_cut="long", output_root=self.destination)
        self.bundles[scene_id] = str(bundle)
        print(f"[TakeLab] Captured Long scene {scene_id} ({len(plan['shots'])} timed shot ranges).", flush=True)

    def capture_short(self, voice, shots, frames, fps):
        episode = short_episode(self.episode)
        scene_id = episode["script"]["scenes"][0]["scene_id"]
        plan = {"scene_id": scene_id, "frames": frames, "shots": shots}
        bundle = takelab.export_scene(episode, scene_id, voice, None, native_plan=plan, native_fps=fps,
                                     preview_tempo=1.0, animation_cut="short", output_root=self.destination)
        self.bundles[scene_id] = str(bundle)
        expected = {scene["scene_id"] for scene in self.episode["script"]["scenes"]} | {scene_id}
        if self.bundles.keys() != expected:
            raise ValueError("TakeLab did not capture all Long scenes and the Short.")
        takelab.write_json(self.destination / "episode-sources.json", {"bundles": list(self.bundles.values())})
        print(f"[TakeLab] Captured Short ({len(shots)} timed shot ranges).", flush=True)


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
        self.cut = source.get("animation_cut")
        if self.cut == "short":
            episode = short_episode(episode)
        self.scene_id = source["scene_id"]
        if (source.get("episode_id") != episode["episode_id"] or "drive_preview_tempo" not in source
                or source["scene_sha256"] != takelab.fingerprint(validate_scene_id(episode, self.scene_id))):
            raise ValueError("The delivery must come from the current buffered scene's M2 TakeLab source export.")
        if delivery.get("scene_frames") != assembly_data["frames"]:
            raise ValueError("The Phase 5 scene length disagrees with the approved assembly.")
        if self.cut and any(shot["kind"] != "motion" for shot in assembly_data["shots"]):
            raise ValueError("Fully animated cuts require a verified animation for every shot.")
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
                if choice["attempt"] == "still":
                    warnings.append(f"{shot['shot']} animation - {choice['reason']}")
                else:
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


class EpisodeDelivery:
    full_animation = True

    def __init__(self, episode, manifest):
        self.scenes = {}
        self.short = None
        for receipt_path in takelab.read_json(manifest)["receipts"]:
            scene = SceneDelivery(episode, receipt_path)
            if scene.cut == "short" and self.short is None:
                self.short = scene
            elif scene.cut == "long" and scene.scene_id not in self.scenes:
                self.scenes[scene.scene_id] = scene
            else:
                raise ValueError("The animated preview has a duplicate or non-animation scene.")
        if self.scenes.keys() != {scene["scene_id"] for scene in episode["script"]["scenes"]} or self.short is None:
            raise ValueError("Finish every Long scene and the Short before saving the animated preview.")
        parts = [scene.provenance for _, scene in sorted(self.scenes.items())]
        parts.append(self.short.provenance)
        self.provenance = {"coverage": "long_and_short", "scenes": parts,
                           "episode_delivery_sha256": takelab.fingerprint(parts)}
        warnings = []
        for label, part in zip([*(f"Scene {scene}" for scene in sorted(self.scenes)), "Short"], parts, strict=True):
            warnings.extend(f"{label} · {warning}" for warning in part.get("creator_review", []))
        if warnings:
            self.provenance["creator_review"] = warnings

    @property
    def used(self):
        return all(scene.used for scene in self.scenes.values())

    @property
    def short_needs_legacy_art(self):
        return self.short.source.get("picture_sha256") is not None

    def legacy_storyboard(self, scene_id=None):
        return self.storyboard_version(scene_id) is None

    def storyboard_version(self, scene_id=None):
        delivery = self.short if scene_id is None else self.scenes[scene_id]
        return delivery.source.get("storyboard_version")

    def scene_media(self, work_dir, scene_id, voice, plan, fps, tempo):
        options = self.scenes[scene_id].scene_media(work_dir, scene_id, voice, plan, fps, tempo)
        self.foley_windows = self.scenes[scene_id].foley_windows
        return {**options, "scene_picture_required": True}

    def short_picture(self, work_dir, voice, shots, frames, fps):
        scene = self.short
        plan = {"scene_id": scene.scene_id, "frames": frames, "shots": shots}
        source = scene.source
        if (source["native_fps"] != fps or scene.frames != frames
                or source["native_plan_sha256"] != takelab.fingerprint(plan)
                or source["voice_sha256"] != takelab.sha256(Path(voice))):
            raise ValueError("The Short voice or shot plan changed. Capture the animated Short again.")
        picture = work_dir / "takeLab-short-input.mp4"
        scene.copy_locked(scene.picture, picture, scene.provenance["picture_sha256"])
        return picture
