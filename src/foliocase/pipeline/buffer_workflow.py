"""Orchestrate the production buffer from book selection through artwork."""

from datetime import datetime, timezone

from foliocase.artwork.artwork_assets import refresh_buffered_visuals, upload_visuals
from foliocase.drafting.format_draft import format_draft
from foliocase.drafting.production_plan import PLAN_FILE, attach_plan, verify_plan
from foliocase.editorial.buffer_editorial import apply_editorial_review, prepare_title_packaging
from foliocase.channel.series import episode_series
from foliocase.channel.queue_submissions import hydrate as hydrate_submission
from foliocase.artwork.cast_gate import (
    CAST_DECISION_FILE, cast_approval_enabled, cast_approved, cast_review, portrait_rows, retakes,
)
from foliocase.editorial.story_review import review_outdated, review_story, story_gate
from foliocase.artwork.visual_review import review_enabled, review_pending, review_visual_prompts
from foliocase.editorial.variation import compare_script, recent_episodes
from foliocase.channel.channel_profile import authored_episode, branded_copy, episode_content
from foliocase.services import cost_receipt as cost
from foliocase.drafting.draft_generation import generate_hinglish_script
from foliocase.drafting.draft_validation import narration_word_count
from foliocase.services.drive_utils import channel_drive_root, get_drive_service, get_or_create_folder, read_json, upsert_json
from foliocase.editorial.editorial_lessons import load_lessons
from foliocase.editorial.editorial_review import source_excerpts
from foliocase.channel.episode_queue import (
    archive_records, choose_next_episode, prepare_book_context, recent_buffer_records,
    recent_original_example_names,
)
from foliocase.channel import episode_selection as selection
from foliocase.publishing.publishing_schedule import scheduled_slot_due
from foliocase.artwork.visual_direction import normalize_visual_bible, visual_character_entries
from foliocase.video.visual_pacing import AUDIO_FIRST_VERSION


def optional_cast_decision(service, folder_id):
    try:
        return read_json(service, CAST_DECISION_FILE, folder_id)
    except FileNotFoundError:
        return None


def main(refresh_episode=None, *, review_mode="report", selection_only=False, refresh_scene=None, refresh_asset=None,
         target_episode=None):
    service = get_drive_service()
    root_id = channel_drive_root(service, get_or_create_folder)
    state_id = get_or_create_folder(service, "state", root_id)
    buffer_id = get_or_create_folder(service, "buffer", root_id)
    brand = read_json(service, "brand.json", state_id)
    if refresh_episode:
        refresh_buffered_visuals(service, buffer_id, refresh_episode, brand, scene_id=refresh_scene, asset=refresh_asset)
        return

    archive_id = get_or_create_folder(service, "archive", root_id)
    books_data = read_json(service, "books.json", state_id)
    history_data = read_json(service, "history.json", state_id)
    if target_episode is None and not selection_only and not scheduled_slot_due(
            brand, history_data, datetime.now(timezone.utc), prepare=True):
        print("The next Long slot is outside the current buffer preparation window.", flush=True)
        return
    archived = archive_records(service, archive_id, books_data.get("queue", []))
    book, selection_notes = choose_next_episode(
        service, state_id, buffer_id, books_data, history_data, archived, brand, preview=selection_only,
        target_episode=target_episode,
    )
    if not book:
        print("No eligible pending book. Buffer skipped.")
        return

    part_num = book.get("parts_done", 0) + 1
    episode_id = f"ep_{book['id']}_p{part_num}"
    cost.bind(episode_id)
    print(f"Selected: {episode_id} — {book['title']} ({book['category']})")
    # Episode content may live in state/submissions; older entries keep it inline.
    book = hydrate_submission(service, state_id, book)
    if selection_only:
        print(f"Episode angle: {selection_notes['angle']}", flush=True)
        return
    ep_folder_id = get_or_create_folder(service, episode_id, buffer_id)
    cost.bind(episode_id, service, ep_folder_id)
    try:
        package = read_json(service, "episode.json", ep_folder_id)
    except FileNotFoundError:
        package = None
    resume_visuals = package is not None
    if target_episode and package is not None and package.get("episode_id") != target_episode:
        raise ValueError("The saved draft does not match the selected episode.")
    if package and package.get("generation_mode") == "trial":
        raise ValueError("Trial drafts belong under FolioCase/trials. Generate the production draft from its book sources.")
    if resume_visuals:
        cost.cache_hit("text")
    prior_example_names = ()
    recent = []
    if package is None or review_outdated(package) or (
        package.get("status") == "awaiting_visuals"
        and not package.get("editorial_review", {}).get("auto_reframe_attempted")
    ):
        buffered = recent_buffer_records(service, buffer_id)
        prior_example_names = recent_original_example_names(history_data, archived, buffered, episode_id)
        recent = list(recent_episodes(history_data, archived, buffered, episode_id))
    if package is None:
        upsert_json(service, selection.SELECTION_FILE, selection_notes, ep_folder_id)
        sources = []
        if book.get("content_submission") is not None:
            series = episode_series(service, book, episode_id)
            script, profile, sources = format_draft(book, brand, service, ep_folder_id, recent=recent, state_id=state_id,
                                                    series=series)
        else:
            book = prepare_book_context(service, state_id, book)
            profile = episode_content(brand)
            script = generate_hinglish_script(book, brand, service=service, folder_id=ep_folder_id,
                                             selection_notes=selection_notes,
                                             recent_example_names=prior_example_names,
                                             lessons=load_lessons(service, state_id))
            if profile:
                script["channel_copy"] = branded_copy(brand, profile)
        script["visual_asset_cache"] = 1
        if script.get("story_bible"):
            # Head count, expression and style lock in each prompt, a prompt review and an image check.
            script["visual_continuity"] = 1
        package = {
            "episode_id": episode_id, "book_id": book["id"], "book_title": book["title"],
            "author": book["author"], "category": book["category"], "part": part_num,
            "parts_total": book.get("parts_total", 1), "status": "awaiting_visuals", "script": script,
            "selection": selection_notes,
            **({"content_profile": profile} if profile else {}),
            **({"documentary_sources": sources} if sources else {}),
            "audio_first_visuals": AUDIO_FIRST_VERSION,
            "word_count": sum(narration_word_count(scene["narration"]) for scene in script["scenes"]),
        }
        attach_plan(package, book)
        if authored_episode(package):
            package["variation_review"] = compare_script(
                script, recent, refrain=book["content_submission"].get("refrain", ""),
            )
        if script.get("story_bible"):
            package["story_review"] = review_story(script, recent, profile=script.get("story_profile"),
                                                   plan=package.get("production_plan"))
        upsert_json(service, "episode.json", package, ep_folder_id)
    if package.get("status") == "awaiting_visuals":
        verify_plan(package)
        if "production_plan" in package:
            upsert_json(service, PLAN_FILE, package["production_plan"], ep_folder_id)
        if review_outdated(package):
            # Buffer edits since the review: review the edited story before the gate (an approval needs a new one).
            package["story_review"] = review_story(package["script"], recent, profile=package["script"].get("story_profile"),
                                                   plan=package.get("production_plan"))
            package.pop("story_review_outdated", None)
            upsert_json(service, "episode.json", package, ep_folder_id)
            counts = {}
            for row in package["story_review"]["findings"]:
                counts[row["severity"]] = counts.get(row["severity"], 0) + 1
            print(f"Story re-checked after edits: {package['story_review']['status']} "
                  f"({', '.join(f'{count} {kind}' for kind, count in sorted(counts.items())) or 'no findings'}).",
                  flush=True)
        if not story_gate(service, ep_folder_id, package):
            return
        if not authored_episode(package):
            if not apply_editorial_review(
                service, ep_folder_id, package, book, review_mode, brand=brand,
                recent_example_names=prior_example_names,
            ):
                return
            package["documentary_sources"] = source_excerpts(book)
            prepare_title_packaging(service, ep_folder_id, package, brand)
        if review_enabled(package["script"]) and review_pending(package["script"]):
            review_visual_prompts(package["script"])
            upsert_json(service, "episode.json", package, ep_folder_id)
        prefix = "" if package["script"].get("visual_asset_cache") == 1 else package.get("visual_file_prefix", "")
        art = {"category": package.get("category", ""), "prefix": prefix}
        if cast_approval_enabled(brand, package["script"]):
            decision = optional_cast_decision(service, ep_folder_id)
            art["portrait_retakes"] = retakes(decision)
            upload_visuals(service, ep_folder_id, package["script"], brand, episode_id, portraits_only=True, **art)
            rows = portrait_rows(package["script"])
            if not cast_approved(rows, decision):
                package["cast_review"] = cast_review(rows, decision)
                upsert_json(service, "episode.json", package, ep_folder_id)
                print(f"Waiting for cast approval of {episode_id} in Buffer → Cast before scene art "
                      f"({len(rows)} portraits).", flush=True)
                return
            package["cast_review"] = {**cast_review(rows, decision), "approved": True}
        upload_visuals(service, ep_folder_id, package["script"], brand, episode_id,
                       resume=resume_visuals, defer_long=package.get("audio_first_visuals") == AUDIO_FIRST_VERSION, **art)
        package["status"] = "buffered"
        upsert_json(service, "episode.json", package, ep_folder_id)

    # Re-read just before updating so a render or queue replenishment during generation is retained.
    books_data = read_json(service, "books.json", state_id)
    for queued in books_data["queue"]:
        if queued["id"] == book["id"] and queued.get("status") == "pending":
            bible = normalize_visual_bible(package["script"].get("visual_bible"))
            if bible and part_num < queued.get("parts_total", 1):
                queued["visual_bible"] = bible
                queued["visual_cast"] = [
                    {"id": char["id"], "appearance": char["appearance"]}
                    for _, char in visual_character_entries(package["script"].get("characters"))
                ]
            queued["parts_done"] = max(part_num, queued.get("parts_done", 0))
            if queued["parts_done"] >= queued.get("parts_total", 1):
                queued["status"] = "buffered"
            break
    upsert_json(service, "books.json", books_data, state_id)
    history_data = read_json(service, "history.json", state_id)
    history_data["last_category"] = book["category"]
    upsert_json(service, "history.json", history_data, state_id)
    print(f"Buffered {episode_id} ({package.get('word_count', 'unknown')} words).")
