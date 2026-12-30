"""Build a self-contained, offline review from unpacked private TakeLab cuts."""

import argparse
from html import escape
from pathlib import Path
import shutil

from foliocase.trials import takelab, takelab_keyframes as keys, takelab_motion as motion, takelab_storyboard as board


PROFILES = Path(__file__).resolve().parents[3] / "docker/takelab-comfy/motion-pilot"
EDITABLE = {"opening", "action", "ending", "framing", "camera_angle", "camera_movement", "props", "requires_end_frame"}


def selected_plan(bundle, stage, manifest_sha):
    candidates = [takelab.read_json(path) | {"directory": path.parent} for path in sorted(bundle.glob(f"{stage}/*/plan.json"))]
    return [row for row in candidates if row.get("bundle_sha256") == manifest_sha]


def planned_shots(source, keyframe_plans):
    if keyframe_plans:
        signatures = {takelab.fingerprint(plan["shots"]) for plan in keyframe_plans}
        if len(signatures) == 1:
            return keyframe_plans[0]["shots"]
    rows = [row for row in source.get("source_shots", []) if not row.get("card")]
    shots = []
    for row in rows:
        start, end = row["start_frame"], row["end_frame"]
        count = (end - start + keys.MAX_SHOT_FRAMES - 1) // keys.MAX_SHOT_FRAMES
        for part in range(count):
            shots.append({**row, "id": f"shot-{len(shots) + 1:03d}", "prompt": row.get("visual_prompt", ""),
                          "source_shot": row["number"], "start_frame": start + (end - start) * part // count,
                          "end_frame": start + (end - start) * (part + 1) // count})
    return shots


def copy_media(source, output, name):
    target = output / name
    if target.exists() and takelab.sha256(target) == takelab.sha256(source):
        return name
    shutil.copyfile(source, target)
    return name


def archived_media(shot, source, plans, output, *, animate=False):
    rows = []
    for plan in plans:
        folder = plan["directory"]
        group = folder / shot / "animate" if animate else folder / shot
        expected = next((row for row in plan["shots"] if row.get("shot" if animate else "id") == shot), None)
        if not expected or not (expected["start_frame"] == source["start_frame"] and expected["end_frame"] == source["end_frame"]):
            continue
        for take in sorted(group.glob("take-[0-9]*")):
            record_path = take / ("result.json" if animate else "keyframe.json")
            review_path = take / "review.json"
            if not record_path.is_file():
                if (take / "failure.json").is_file():
                    rows.append({"take": take.name, "revision": folder.name, "status": "Technical failure"})
                continue
            request = takelab.read_json(take / "request.json")
            if (request.get("plan_sha256") != takelab.sha256(folder / "plan.json") or request.get("shot") != shot):
                raise ValueError(f"Archived {shot} take does not match its saved plan.")
            media = take / ("picture.mp4" if animate else "keyframe.png")
            record = motion.verified_result(take) if animate else keys.verified_candidate(take)
            review = takelab.read_json(review_path) if review_path.is_file() else None
            if review:
                expected_review = (motion.assess(take, "animate", review["evidence"]) if animate
                                   else keys.assess(record, review["evidence"]))
                if review != expected_review:
                    raise ValueError(f"Archived review for {shot} no longer matches its media.")
            row = {"take": take.name, "revision": folder.name, "status": "Unreviewed" if not review else
                   (review["evidence"]["verdict"] if animate else review["status"]), "review": review,
                   "media": copy_media(media, output, f"{shot}-{folder.name}-{take.name}{media.suffix}")}
            if animate:
                row["generation"] = record.get("generation", {"engine": request["engine"], "fps": request["fps"],
                                       "workflow_sha256": request["workflow_sha256"]})
            rows.append(row)
    return rows


def present_report(data, destination):
    def field(label, value):
        return f"<p><strong>{escape(label)}</strong> {escape(str(value))}</p>"

    def media(rows, video):
        if not rows:
            return "<p>No verified file in this bundle.</p>"
        items = []
        for row in rows:
            link = escape(row.get("media", ""))
            picture = (f'<video src="{link}" controls muted preload="none"></video>' if video
                       else f'<img src="{link}" alt="Saved storyboard keyframe" loading="lazy">') if link else ""
            evidence = (row.get("review") or {}).get("evidence", {})
            correction = field("Saved review", evidence["correction"]) if evidence.get("correction") else ""
            items.append(f"<figure>{picture}<figcaption>{escape(row['take'])} · {escape(row['status'])}</figcaption>"
                         f"{correction}</figure>")
        return '<div class="media">' + "".join(items) + "</div>"

    sections = []
    for row in data["shots"]:
        brief = row["storyboard"]
        details = "".join(field(label, brief[key]) for key, label in (
            ("beat", "Narration"), ("framing", "Framing"), ("camera_angle", "Camera angle"),
            ("camera_movement", "Camera movement"), ("opening", "Opening"), ("action", "Action"), ("ending", "Ending")))
        notes = "".join(field("Review", note) for note in row["notes"])
        start, end = row["start_frame"] / data["fps"], row["end_frame"] / data["fps"]
        sections.append(f'<section id="{row["id"]}"><h2>{row["id"]} <small>{start:.2f}–{end:.2f}s</small></h2>'
                        f"{details}{notes}<details><summary>Compiled prompts</summary>"
                        f"{field('First frame', row['opening_prompt'])}{field('Motion', row['motion_prompt'])}</details>"
                        f"<h3>Saved keyframes</h3>{media(row['keyframes'], False)}"
                        f"<h3>Saved takes</h3>{media(row['takes'], True)}</section>")
    destination.write_text("""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>TakeLab storyboard review</title>
<style>body{font:17px/1.55 system-ui;color:#242424;background:#f7f6f3;max-width:72rem;padding:1.5rem;margin:auto}
section{background:white;padding:1.3rem;margin:1.5rem 0;border:1px solid #dedad1;border-radius:.5rem}
small,figcaption{color:#605c54;font-size:.9rem}.media{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,17rem),1fr));gap:1rem}
figure{margin:0}img,video{width:100%;height:auto;background:#242424;border-radius:.3rem}summary{cursor:pointer}</style>
""" + f"<h1>Storyboard review · {escape(data['label'])}</h1><p>Saved media is shown for comparison. The revised "
        "directions have not been rendered.</p><p><a href=\"storyboard.json\">Shot briefs and model settings</a></p>"
        + "".join(sections) + "</html>", encoding="utf-8")


def build_report(bundle, output, corrections=None):
    bundle, output = Path(bundle).resolve(), Path(output).resolve()
    if output.is_relative_to(bundle):
        raise ValueError("Write the local review outside the saved input bundle.")
    source = takelab.bundle_plan(bundle)
    source_sha = takelab.sha256(bundle / "render_plan.json")
    keyframe_plans = selected_plan(bundle, "keyframes", source_sha)
    motion_plans = selected_plan(bundle, "motion", source_sha)
    shots = planned_shots(source, keyframe_plans)
    corrections = corrections or {}
    if set(corrections) - {shot["id"] for shot in shots}:
        raise ValueError("A storyboard correction names a shot outside the supplied bundle.")
    output.mkdir(parents=True, exist_ok=True)
    models = {}
    for name, filename, endpoint in (("LTX fast", "profiles.json", False), ("LTX detail", "profiles-detail.json", False),
                                     ("LTX first/last", "profiles-detail.json", True),
                                     ("Wan recovery", "profiles-wan-recovery.json", False),
                                     ("Wan first/last", "profiles-wan-flf.json", True)):
        path = PROFILES / filename
        tier = next(iter(takelab.read_json(path)))
        row, graph, fps, step, portrait = motion.animation_profile(path, {"tier": tier, "end_image": endpoint,
            "animation_cut": source["source"].get("animation_cut")}, "animate")
        models[name] = {"engine": row["engine"], "native_fps": fps, "frame_step": step, "portrait": portrait,
                        "graph_sha256": takelab.fingerprint(graph), "controls": motion.animation_controls(graph)}
    data = {"label": f"{source['source']['episode_id']} · {source['source']['scene_id']}", "source_sha256": source_sha,
            "fps": source["fps"], "models": models, "shots": []}
    rows = {row["number"]: row for row in source.get("source_shots", [])}
    for shot in shots:
        authored = rows[shot["source_shot"]]
        old = shot["prompt"]
        brief = shot.get("storyboard") or board.make_brief(beat=shot.get("narration_anchor", ""), visual=old,
                    framing=authored.get("framing"), people=shot.get("character_ids", []), action=shot.get("action", ""))
        override = corrections.get(shot["id"], {})
        if not isinstance(override, dict) or set(override) - EDITABLE:
            raise ValueError(f"{shot['id']} has an unsupported storyboard correction.")
        for key, value in override.items():
            if key == "requires_end_frame" and type(value) is bool:
                continue
            if key == "props" and isinstance(value, list) and all(isinstance(prop, str) and prop.strip() for prop in value):
                continue
            if key not in {"props", "requires_end_frame"} and isinstance(value, str) and value.strip():
                continue
            raise ValueError(f"{shot['id']} has an invalid {key} correction.")
        brief = {**brief, **override}
        notes = list(brief["issues"])
        if shot.get("action") == board.GENERIC_ACTION:
            notes.append("The archived motion prompt did not specify the visible story action.")
        if override:
            notes.append("The local correction has not been rendered or approved.")
        if brief["requires_end_frame"]:
            notes.append("Check a separately reviewed ending image before dispatching animation.")
        cut = shot.get("animation_cut") or source["source"].get("animation_cut")
        data["shots"].append({"id": shot["id"], "start_frame": shot["start_frame"], "end_frame": shot["end_frame"],
                              "storyboard": brief, "archived_prompt": old, "notes": notes,
                              "opening_prompt": board.opening_prompt(brief, cut), "motion_prompt": board.motion_prompt(brief, cut),
                              "keyframes": archived_media(shot["id"], shot, keyframe_plans, output),
                              "takes": archived_media(shot["id"], shot, motion_plans, output, animate=True)})
    takelab.write_json(output / "storyboard.json", data)
    present_report(data, output / "index.html")
    return output / "index.html"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path, help="Unpacked, local TakeLab cut")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--corrections", type=Path, help="Local JSON object keyed by shot ID")
    args = parser.parse_args()
    corrections = takelab.read_json(args.corrections) if args.corrections else None
    print(build_report(args.bundle, args.output, corrections))


if __name__ == "__main__":
    main()
