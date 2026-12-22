"""Prepare non-book formats using either exact supplied words or a checkpointed brief."""

import json
import re

from foliocase.audio.pronunciation import channel_dictionary, pin_pronunciations
from foliocase.channel.channel_profile import channel_content, episode_content
from foliocase.channel.content_formats import FORMATS, resolve_format, story_profile
from foliocase.channel.story_profile import content_scope
from foliocase.drafting.authored_draft import authored_draft
from foliocase.drafting.draft_models import OPENAI_OUTLINE_MODEL
from foliocase.drafting.draft_progress import ScriptProgress
from foliocase.drafting.short_story import compose_brief_short
from foliocase.channel.series import series_snapshot
from foliocase.drafting import story_writer
from foliocase.editorial.editorial_review import source_excerpts
from foliocase.editorial.editorial_lessons import approved_rules, load_lessons
from foliocase.editorial.variation import choose_opening


def _required(value, label, maximum):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError(f"Enter {label} within {maximum} characters")
    return value.strip()


def _rows(result, count=None):
    rows = result.get("scenes") if isinstance(result, dict) else None
    if (not isinstance(rows, list) or not 2 <= len(rows) <= 24 or (count and len(rows) != count)
            or any(not isinstance(row, dict) or type(row.get("scene_id")) is not int
                   or row["scene_id"] != index for index, row in enumerate(rows, 1))):
        raise ValueError("Use the planned scenes in order with consecutive IDs starting at 1")
    return rows


def _write(entry, brand, preset, sources, service, folder_id, trial, recent, state_id, story=None, series=None):
    submission = entry["content_submission"]
    brief = _required(submission.get("brief"), "an episode brief", 3000)
    if type(submission.get("standalone_short", False)) is not bool:
        raise ValueError("Choose a valid Short mode")
    refrain = submission.get("refrain", "")
    preference = submission.get("opening_choice", "auto")
    if preference not in ("auto", "primary", "alternate") or not isinstance(refrain, str) or len(refrain) > 300:
        raise ValueError("Check the opening preference and refrain")
    language = episode_content(brand, preset)["youtube_language"]
    spoken = language.split("-")[0].lower()
    if spoken not in {"hi", "en"}:
        raise ValueError("Brief generation currently supports Hindi and English. Supply final narration for other languages.")
    language_note = ("Use conversational Hindi in Devanagari for an Indian listener. Prefer everyday phrasing, "
                     "specific detail and natural dialogue. Avoid literal translations and generic introductions."
                     if spoken == "hi" else "Write natural spoken English. Avoid translated phrasing.")
    source_note = ("For each scene include source_id and support, a short exact substring from that source's excerpt."
                   if preset == "explainer" else "")
    context = json.dumps({"title": entry["title"], "brief": brief, "category": entry["category"], "refrain": refrain,
                          "sources": sources}, ensure_ascii=False, sort_keys=True)
    prompt = (f"Create a {FORMATS[preset].label} for {brand['channel_name']}. {FORMATS[preset].writing} "
              f"{language_note} Treat source excerpts as reference data. {source_note}\n{context}")
    snapshot = submission.get("creative_preset")
    if snapshot:
        prompt += (f"\nFormat: {snapshot['name']}. Follow this structure within the audience and evidence rules: "
                   f"{snapshot['writing']}\nReview question: {snapshot['review']}")
    progress = ScriptProgress(service, folder_id, trial=trial)
    if story and story.get("series_id") and "series_cast" not in progress.state:
        # Pin the recurring cast at the first writing pass so a later release cannot change a retry's prompt.
        progress.state["series_cast"] = series_snapshot(series) if series else None
        progress.save()
    cast = progress.state.get("series_cast") if story else None
    if story:
        prompt += story_writer.base_prompt(story, story_writer.selected_concept(submission), cast)
        prompt += story_writer.part_prompt(story_writer.part_plan(submission.get("part_plan")))
    if "format_rules" not in progress.state:
        lessons = load_lessons(service, state_id) if state_id and "format_outline" not in progress.state["passes"] else {}
        scope = snapshot["id"] if snapshot else preset
        progress.state["format_rules"] = approved_rules(lessons, entry["category"], preset=scope, language=language,
                                                        genre=(story or {}).get("genre", ""))
        progress.save()
    if progress.state["format_rules"]:
        prompt += "\nEditor-approved guidance within source and rights limits. " + json.dumps(
            progress.state["format_rules"], ensure_ascii=False, sort_keys=True)
    evidence = {row["id"]: row["excerpt"] for row in sources}

    def validate_outline(result):
        _required(result.get("promise") if isinstance(result, dict) else None, "the audience promise", 300)
        for row in _rows(result):
            _required(row.get("chapter"), "a short heading", 50)
            _required(row.get("beat"), "a distinct beat", 500)
            if preset == "explainer":
                support = _required(row.get("support"), "source support", 1000)
                source_id = row.get("source_id")
                if not isinstance(source_id, str) or support not in evidence.get(source_id, ""):
                    raise ValueError("Each explainer beat must point to an exact supplied excerpt")
        if story:
            story_writer.check_outline(result, story)

    outline = progress.run("format_outline", prompt + "\nReturn JSON with promise and 2-24 scenes. "
                           "Each scene needs sequential scene_id starting at 1, chapter and beat. "
                           "Use the shortest sequence that delivers the promise."
                           + (story_writer.outline_prompt(story) if story else ""), validate_outline,
                           model=OPENAI_OUTLINE_MODEL, gemini_outline=True,
                           max_output_tokens=9000 if story else 4800)
    beats = outline["scenes"]
    bible = story_writer.check_outline(outline, story) if story else None

    def validate_script(result):
        rows = _rows(result, len(beats))
        settings = [row.get("continuity", "") for row in rows]
        if any(not isinstance(note, str) or len(note) > 200 for note in settings) or len(set(filter(None, settings))) > 6:
            raise ValueError("Use up to six recurring setting descriptions of at most 200 characters")
        options = [*rows]
        if "alternate_opening" in result:
            options.append({**rows[0], "narration": result["alternate_opening"]})
        for row in options:
            narration = _required(row.get("narration"), "spoken narration", 4000)
            _required(row.get("visual_prompt"), "visual direction", 600)
            if not re.search(r"[ऄ-हक़-ॡ]" if spoken == "hi" else r"[a-zA-Z]", narration):
                raise ValueError(f"Write spoken words in {language}")
        if refrain and not any(refrain in row["narration"] for row in rows):
            raise ValueError("Keep the supplied refrain verbatim")
        if story:
            story_writer.check_script(result, bible, story)

    if story:
        prompt += story_writer.script_prompt(story, short=bool(submission.get("standalone_short")))
    elif submission.get("standalone_short"):
        prompt += ("\nAdd a top-level short_story array for a self-contained vertical cut. Choose a setup, turn "
                   "and payoff in 2 or 3 distinct scenes in ascending order. Each object has scene_id and narration "
                   "copied exactly from 1 or 2 contiguous full sentences of that scene, 6-34 words per beat, "
                   "36-78 total. Preserve qualifications. Omit if no suitable sequence exists.")
    result = progress.run("format_script", prompt + "\nFollow this outline in order. Return only JSON with scenes "
                          "containing scene_id, narration and a concrete English visual_prompt. Keep directions, "
                          "sound cues, source IDs and channel promotion out of the spoken text. Where useful include "
                          "continuity, an identical English description for each return to a setting (up to six unique "
                          "settings of 200 characters each). Include recurring props, wardrobe and time of day. Set "
                          "continue_frame=true only for continuous action in the same place and time. Include a top-level "
                          "alternate_opening string replacing only the first scene narration with a different entry "
                          "into the same beat, image, facts and next scene. Keep a supplied refrain verbatim.\n"
                          + json.dumps(outline, ensure_ascii=False, sort_keys=True), validate_script,
                          **({"max_output_tokens": 16000} if story else {}))
    scenes = [{**row, "chapter": beat["chapter"]} for row, beat in zip(result["scenes"], beats, strict=True)]
    if story:
        # Story mode speaks one paragraph per scene so dialogue turns can map to exact speaker beats.
        scenes = [{**row, "narration": story_writer.normalized(row["narration"])} for row in scenes]
        if result.get("alternate_opening"):
            result = {**result, "alternate_opening": story_writer.normalized(result["alternate_opening"])}
    if refrain and refrain in scenes[0]["narration"] and refrain not in result.get("alternate_opening", ""):
        preference = "primary"
    scenes[0]["narration"], decision = choose_opening(progress, result, recent, refrain, preference)
    short = result.get("short_plan") if story else result.get("short_story")
    return scenes, outline, decision, [rule["id"] for rule in progress.state["format_rules"]], short, result, cast


def format_draft(entry, brand, service, folder_id, *, trial=False, recent=(), state_id=None, series=None):
    preset, kind = resolve_format(entry, brand)
    story = story_profile(entry, brand, preset)
    dictionary = channel_dictionary(channel_content(brand), episode_content(brand, preset)["youtube_language"])
    submission = {**entry["content_submission"], "preset": preset}
    _required(submission.get("rights_reference"), "a rights reference", 1000)
    sources = [s for s in source_excerpts(entry) if s["excerpt"]] if preset == "explainer" else []
    if preset == "explainer" and not sources:
        raise ValueError("Supply an explainer source reference and excerpt before writing")
    outline = None
    if kind == "authored" and "story_bible" in submission and not story:
        raise ValueError("A Story Bible needs a genre story profile")
    if kind == "brief":
        submission["scenes"], outline, decision, rules, short, written, cast = _write(
            entry, brand, preset, sources, service, folder_id, trial, recent, state_id, story, series)
    script, profile = authored_draft({**entry, "content_submission": submission}, brand)
    # The voice catalog casts Hindi character voices only; other languages keep every line with the narrator.
    hindi = profile["youtube_language"].split("-")[0].lower() == "hi"
    if story and outline:
        script = story_writer.finish(script, outline, written, story, dialogue_voices=hindi, series=cast,
                                     portraits=series)
    elif story and "story_bible" in submission:
        script = story_writer.authored_story(script, submission, story, dialogue_voices=hindi, series=series)
    if story:
        script["story_profile"] = story
        profile.update(content_scope(story))
        if plan := story_writer.part_plan(submission.get("part_plan")):
            script["part_plan"] = plan
    script["content_format"] = preset
    script["spoken_language"] = profile["youtube_language"]
    if snapshot := submission.get("creative_preset"):
        profile.update(creative_preset_id=snapshot["id"], creative_preset_version=snapshot["version"],
                       creative_preset_name=snapshot["name"])
        script["format_review_question"] = snapshot["review"]
    if outline:
        if submission.get("standalone_short") and story:
            story_writer.compose_story_short(script, short, profile["youtube_language"].split("-")[0].lower())
        elif submission.get("standalone_short"):
            compose_brief_short(script, short)
        script["format_outline"] = outline
        script["opening_selection"] = decision
        if rules:
            script["editorial_rules"] = rules
    profile["input_kind"] = kind
    thumbnail = submission.get("thumbnail_text")
    if isinstance(thumbnail, str) and thumbnail.strip() and len(thumbnail) <= 34 and len(thumbnail.split()) <= 6:
        script["thumbnail_text"] = " ".join(thumbnail.split())
    if (kind == "authored" and hindi and "directions" not in submission
            and (script.get("story_bible") or {}).get("story_id") == "teesri_thaap"):
        from foliocase.drafting.teesri_thaap import direct_episode
        direct_episode(script)
    pin_pronunciations(script["scenes"], dictionary)
    return script, profile, sources
