"""Keep daily preview choices separate from automatic approvals."""

from pathlib import Path
import re

from PIL import Image, ImageDraw

from foliocase.trials import takelab, takelab_keyframes as keys, takelab_motion as motion


def review_filename(bundle, name):
    manifest = bundle / "render_plan.json"
    source = takelab.read_json(manifest).get("source", {}) if manifest.is_file() else {}
    cut = source.get("animation_cut")
    if cut in {"long", "short"} and type(source.get("scene_id")) is int:
        return f"{cut}-{source['scene_id']}-{name}"
    return name


def animation_sheet(base, shot_id, chosen):
    """Show start, midpoint and end frames of the two saved animation takes."""
    if not re.fullmatch(r"shot-[0-9]{3,}", shot_id):
        raise ValueError("Invalid animation shot ID.")
    output = Path("output/trials/takelab-review")
    output.mkdir(parents=True, exist_ok=True)
    sheet = Image.new("RGB", (1200, 280 * motion.MAX_ATTEMPTS), "#141820")
    draw = ImageDraw.Draw(sheet)
    for number in range(1, motion.MAX_ATTEMPTS + 1):
        take = base / f"take-{number}"
        if failure := motion.failed_media(base, "animate", number):
            draw.text((12, (number - 1) * 280 + 120), f"TAKE {number} excluded: {failure[0]}", font_size=18)
            continue
        result = motion.verified_result(take)
        frames = result["review_frames"]
        y = (number - 1) * 280
        for index, name in enumerate(sorted(frames, key=frames.get)):
            if name not in result["files"]:
                raise ValueError("Missing verified animation sample.")
            with Image.open(take / name) as image:
                image.thumbnail((392, 220), Image.Resampling.LANCZOS)
                sheet.paste(image, (4 + 400 * index, y + 4))
        evidence = takelab.read_json(take / "review.json")["evidence"]
        issues = [key for key in motion.QA["animate"] if not evidence[key]]
        if evidence.get("wrong_identity"):
            issues.append("identity")
        if evidence.get("visible_text") or not issues:
            issues.append("lettering")
        label = f"{shot_id}   /   TAKE {number}   /   Check {', '.join(issues) or 'picture'} and identity"
        if number == chosen:
            label += "   /   SELECTED FOR PREVIEW"
        draw.text((12, y + 235), label, fill="#83efbf" if number == chosen else "#ecbb80", font_size=18)
    sheet.save(output / review_filename(base.parents[3], f"{shot_id}-animation.jpg"), quality=90)


def contact_sheet(folder, shot_id, rows, chosen):
    if not re.fullmatch(r"shot-[0-9]{3,}", shot_id):
        raise ValueError("Invalid shot ID for contact sheet.")
    output = Path("output/trials/takelab-review")
    output.mkdir(parents=True, exist_ok=True)
    sheet = Image.new("RGB", (1024, 2 * 352), "#141820")
    draw = ImageDraw.Draw(sheet)
    for number, label in rows.items():
        x, y = (number - 1) % 2 * 512, (number - 1) // 2 * 352
        take = folder / shot_id / f"take-{number}"
        try:
            with Image.open(take / "keyframe.png") as image:
                image.thumbnail((496, 279), Image.Resampling.LANCZOS)
                sheet.paste(image, (x + 8, y + 8))
        except OSError:
            label = "Unreadable image"
        selected = number == chosen
        color = "#83efbf" if selected else "#ecbb80"
        title = f"{shot_id}   /   TAKE {number}" + ("   /   SELECTED FOR PREVIEW" if selected else "")
        draw.text((x + 10, y + 292), title, fill=color, font_size=16)
        draw.text((x + 10, y + 318), label[:64], fill="white", font_size=14)
    sheet.save(output / review_filename(folder.parents[1], f"{shot_id}.jpg"), quality=90)


def select(folder, shot, *, exhausted=False):
    """Prefer clean, minor deviations over larger ones, then the most recent take."""
    base = folder / shot["id"]
    rows, options = {}, []
    for number in range(1, keys.MAX_ATTEMPTS + 1):
        take = base / f"take-{number}"
        if not (take / "review.json").is_file():
            continue
        receipt = takelab.read_json(take / "review.json")
        if receipt["status"] == "approved":
            rows[number] = "Approved"
            if len(rows) > 1:
                contact_sheet(folder, shot["id"], rows, number)
            return None
        choice = keys.creator_option(folder, shot, number)
        rows[number] = ", ".join(receipt["issues"]) or "Pending review"
        if choice is None:
            continue
        try:
            keys.check_picture(take / "keyframe.png")
        except (OSError, ValueError):
            rows[number] = "Invalid or blank image"
            continue
        minor = choice["reason"] == "Minor positioning"
        pending = receipt["evidence"].get("provider_pending") is True
        if exhausted or minor or pending:
            rank = ("Visible text" in receipt["issues"], pending, not minor, -number)
            options.append((rank, choice))
    selected = min(options)[1] if options else None
    if rows:
        contact_sheet(folder, shot["id"], rows, selected and selected["attempt"])
    return selected
