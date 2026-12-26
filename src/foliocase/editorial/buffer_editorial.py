"""Editorial decisions, saved-draft review and title packaging."""

import re
import time

from foliocase.channel.channel_profile import authored_episode
from foliocase.editorial.claim_trace import current_claim_trace
from foliocase.services import cost_receipt as cost
from foliocase.drafting.draft_generation import generate_hinglish_script
from foliocase.drafting.draft_models import advisory_fallback
from foliocase.drafting.draft_progress import ScriptProgress
from foliocase.drafting.draft_validation import draft_narration, narration_word_count, scene_list
from foliocase.services.drive_utils import channel_drive_root, find_folder, get_drive_service, read_json, upsert_json
from foliocase.editorial.editorial_review import (
    DECISION_FILE, REVIEW_FILE, REVIEW_VERSION, build_review, corrected_script, decision_matches,
    draft_correction, editorial_service_unavailable, has_claim_blockers, repair_blockers, reuse_review,
    review_fingerprint, review_input, review_needs_decision, source_excerpts,
)
from foliocase.editorial.editorial_suggestions import run_second_review
from foliocase.drafting.episode_length import LEGACY_WORD_RANGE, length_plan
from foliocase.drafting.episode_opening import DEVANAGARI_LETTER, OPENING_MODES, opening_issue
from foliocase.editorial.episode_packaging import (
    TITLE_PACKAGING_FILE, current_title_variants, title_review_input, title_review_prompt,
    validate_title_variants,
)
from foliocase.channel.episode_queue import optional_drive_json
from foliocase.channel import episode_selection as selection


MAX_EDITORIAL_SERVICE_ATTEMPTS = 2
EDITORIAL_RETRY_DELAY_SECONDS = 24 * 60 * 60


def apply_editorial_review(service, folder_id, package, book, mode, *, trial=False, saved=False,
                           brand=None, recent_example_names=(), retry_unchanged=False, recheck=False):
    previous_review = package.get("editorial_review", {})

    def validate_draft(script):
        cast = {character["id"] for character in script.get("characters", [])}
        plan = length_plan(script)
        expected = plan["scene_count"] if plan else len(package["script"]["scenes"])
        scenes = scene_list(script, 1, expected, cast)
        total = sum(narration_word_count(scene["narration"]) for scene in scenes)
        if not plan and not LEGACY_WORD_RANGE[0] <= total <= LEGACY_WORD_RANGE[1]:
            raise ValueError(f"Revised script has {total} words, outside the accepted range")
        mode = script.get("opening_mode")
        if isinstance(mode, str) and mode in OPENING_MODES:
            if problem := opening_issue(scenes[0], mode, **({"flexible": True} if script.get("story_first") else {})):
                raise ValueError(problem)

    correction = draft_correction(package, book)
    if correction and not saved and not decision_matches(
        optional_drive_json(service, DECISION_FILE, folder_id), previous_review.get("script_sha256", ""),
    ):
        candidate = corrected_script(package, correction)
        validate_draft(candidate)
        package["script"] = candidate
        package["word_count"] = sum(narration_word_count(scene["narration"]) for scene in candidate["scenes"])
        package["visual_file_prefix"] = f"review_{review_fingerprint(review_input(package, book))[:12]}_"
        upsert_json(service, "episode.json", package, folder_id)
        print(f"Applied source-backed edits to saved draft {package['episode_id']}. Reviewing the edited version.",
              flush=True)

    if package.get("status") == "awaiting_visuals" and not package.get("editorial_review"):
        scenes = package["script"]["scenes"]
        closing = scenes[-1]
        narration = draft_narration(closing, closing["scene_id"])
        if narration != closing["narration"]:
            total = sum(narration_word_count(scene["narration"]) for scene in scenes[:-1])
            total += narration_word_count(narration)
            within_budget = length_plan(package["script"]) or LEGACY_WORD_RANGE[0] <= total <= LEGACY_WORD_RANGE[1]
            if within_budget and DEVANAGARI_LETTER.search(narration):
                closing["narration"] = narration
                package["word_count"] = total
    # A held draft must not be released by a later scheduled run using report mode.
    if package.get("editorial_review", {}).get("mode") == "enforce":
        mode = "enforce"
    elif mode == "enforce":
        package["editorial_review"] = {"file": REVIEW_FILE, "mode": mode, "status": "pending"}
        upsert_json(service, "episode.json", package, folder_id)
    fingerprint = review_fingerprint(review_input(package, book))
    try:
        report = read_json(service, REVIEW_FILE, folder_id)
    except FileNotFoundError:
        report = None

    progress = None
    if not recheck and reuse_review(report, fingerprint, mode):
        cost.cache_hit("text")
        print("Reusing saved editorial review.", flush=True)
    else:
        progress = ScriptProgress(service, folder_id, trial=True) if trial else ScriptProgress(service, folder_id)
        if saved:
            script, report = build_review(package, book, progress, mode, validate_draft, revise=False, recheck=recheck)
        else:
            script, report = build_review(package, book, progress, mode, validate_draft)
        upsert_json(service, REVIEW_FILE, report, folder_id)
        package["script"] = script
        package["word_count"] = sum(narration_word_count(scene["narration"]) for scene in script["scenes"])

    claim_hold = has_claim_blockers(report)
    if report["status"] != "reviewed":
        script = package["script"]
        claim_hold = saved or script.get("opening_mode") == "documented" or any(
            scene.get("visual_basis") == "book_case" for scene in script["scenes"]
        )
    approval_needed = claim_hold or (mode == "enforce" and review_needs_decision(report))
    if approval_needed:
        if not claim_hold:
            decision = optional_drive_json(service, DECISION_FILE, folder_id)
            approval_needed = not decision_matches(decision, report["final_sha256"])
        if approval_needed and report["status"] == "reviewed" and not saved:
            progress = progress or (ScriptProgress(service, folder_id, trial=True) if trial else ScriptProgress(service, folder_id))
            script, updated = repair_blockers(
                package, book, report, progress, validate_draft,
                claims_only=mode != "enforce", retry_unchanged=retry_unchanged,
            )
            if updated is not report:
                report = updated
                upsert_json(service, REVIEW_FILE, report, folder_id)
                package["script"] = script
                package["word_count"] = sum(narration_word_count(scene["narration"]) for scene in script["scenes"])
            claim_hold = has_claim_blockers(report)
            approval_needed = claim_hold or (mode == "enforce" and review_needs_decision(report))

    rights_blockers = [
        issue for issue in report["issues"]
        if issue["kind"] == "rights" and issue["severity"] == "blocker"
    ]
    if (rights_blockers and not selection.retelling_allowed(book)
            and book.get("rights_status") not in {"blocked", "review_required"} and brand and not saved
            and package.get("status") == "awaiting_visuals" and not package.get("youtube_upload")
            and not previous_review.get("auto_reframe_attempted")):
        progress = progress or (ScriptProgress(service, folder_id, trial=True) if trial else ScriptProgress(service, folder_id))
        generation_book = dict(book)
        for field in ("editorial_notes", "visual_bible", "visual_cast"):
            generation_book.pop(field, None)
        print("Automatically reframing the unsupported retelling as dramatic, original analysis.", flush=True)
        reframed_script = generate_hinglish_script(
            generation_book, brand, service=service, folder_id=folder_id,
            trial=trial, recent_example_names=recent_example_names, recovery_reframe=True,
        )
        reframed_script["visual_asset_cache"] = 0
        validate_draft(reframed_script)
        package["script"] = reframed_script
        package["word_count"] = sum(narration_word_count(scene["narration"]) for scene in reframed_script["scenes"])
        package["visual_file_prefix"] = f"reframe_{review_fingerprint(review_input(package, book))[:12]}_"
        package["editorial_review"] = {
            **previous_review, "auto_reframe_attempted": True, "status": "pending",
        }
        upsert_json(service, "episode.json", package, folder_id)
        script, report = build_review(package, book, progress, mode, validate_draft)
        report["automatic_reframe"] = {
            "status": "applied",
            "reason": "Replaced unsupported detailed retelling with an original dramatic illustration.",
        }
        package["script"] = script
        package["word_count"] = sum(narration_word_count(scene["narration"]) for scene in script["scenes"])
        if report["status"] == "reviewed" and any(
            issue["severity"] == "blocker" for issue in report["issues"]
        ):
            script, report = repair_blockers(
                package, book, report, progress, validate_draft, claims_only=mode != "enforce",
            )
            package["script"] = script
            package["word_count"] = sum(narration_word_count(scene["narration"]) for scene in script["scenes"])
            report["automatic_reframe"] = {
                "status": "applied",
                "reason": "Replaced unsupported detailed retelling with an original dramatic illustration.",
            }
        upsert_json(service, REVIEW_FILE, report, folder_id)
        claim_hold = has_claim_blockers(report)
        rights_hold = any(
            issue["kind"] == "rights" and issue["severity"] == "blocker" for issue in report["issues"]
        )
        approval_needed = (
            report["status"] != "reviewed" or claim_hold or rights_hold
            or (mode == "enforce" and review_needs_decision(report))
        )

    rights_hold = any(
        issue["kind"] == "rights" and issue["severity"] == "blocker" for issue in report["issues"]
    )
    approval_needed = approval_needed or rights_hold
    checkpoint = {
        "version": REVIEW_VERSION,
        "file": REVIEW_FILE, "mode": mode, "status": "held" if approval_needed else report["status"],
        "script_sha256": report["final_sha256"], "review_status": report["status"],
        "claim_hold": claim_hold,
    }
    if previous_review.get("auto_reframe_attempted") or report.get("automatic_reframe", {}).get("status") == "applied":
        checkpoint["auto_reframe_attempted"] = True
    trace = report.get("claim_trace")
    if trace:
        checkpoint["claim_trace"] = {key: trace[key] for key in ("version", "status", "input_sha256", "counts")}
        package["documentary_sources"] = source_excerpts(book)
    if approval_needed and editorial_service_unavailable(report):
        same_draft = previous_review.get("script_sha256") == fingerprint
        attempts = previous_review.get("service_attempts", 0) + 1 if same_draft else 1
        checkpoint["service_attempts"] = attempts
        if attempts < MAX_EDITORIAL_SERVICE_ATTEMPTS:
            checkpoint["retry_after"] = int(time.time()) + EDITORIAL_RETRY_DELAY_SECONDS
            print("A temporary review failure will be retried after 24 hours.", flush=True)
    package["editorial_review"] = checkpoint
    upsert_json(service, "episode.json", package, folder_id)
    revised = [item["scene_id"] for item in report["revisions"] if item["status"] == "applied"]
    blockers = [issue for issue in report["issues"] if issue["severity"] == "blocker"]
    print(f"Editorial review ({mode}): {report['status']}, {len(report['issues'])} findings, "
          f"{len(blockers)} blockers, revised scenes: {revised or 'none'}. See {REVIEW_FILE}.", flush=True)
    repair = report.get("blocker_repair")
    if repair:
        cleared_ids = sorted(
            {check["scene_id"] for check in repair.get("checks", []) if check["resolved"]},
            key=lambda sid: (sid is None, sid or 0),
        )
        cleared = ["Whole episode" if sid is None else sid for sid in cleared_ids]
        print(f"Automatic blocker repair: {repair['status']}; blockers cleared in scenes: {cleared or 'none'}.",
              flush=True)
        if repair.get("reason"):
            print(f"Automatic blocker repair detail: {repair['reason']}", flush=True)
    if approval_needed:
        for issue in blockers:
            location = f"Scene {issue['scene_id']}" if issue["scene_id"] is not None else "Whole episode"
            print(f"[Editorial blocker] {location} ({issue['kind']}) — {issue['issue']}", flush=True)
            print(f"[Suggested edit] {issue['suggested_fix']}", flush=True)
        if report["status"] == "unavailable":
            print(f"[Editorial review unavailable] {report['summary']}", flush=True)
        if claim_hold:
            print("Editorial hold: remove the disputed claim, supply an evidence excerpt, or complete a pending review retry.",
                  flush=True)
        else:
            print(f"Editorial hold: edit the draft or approve its exact version with {DECISION_FILE}.", flush=True)
    elif not trial and report["status"] == "reviewed":
        run_second_review(service, folder_id, package, book, report, fallback=advisory_fallback())
    return not approval_needed


def prepare_title_packaging(service, folder, package, brand):
    review = package.get("editorial_review", {})
    if review.get("status") != "reviewed" or not current_claim_trace(package):
        return
    payload = title_review_input(package, brand["channel_name"])
    saved = optional_drive_json(service, TITLE_PACKAGING_FILE, folder)
    if current_title_variants(saved, payload):
        return
    progress = ScriptProgress(service, folder)
    try:
        result = progress.run(
            "title_packaging", title_review_prompt(payload),
            lambda result: validate_title_variants(result, payload),
            timeout=45, max_output_tokens=1800,
        )
    except RuntimeError as error:
        print(f"[Warn] Title alternatives unavailable ({type(error).__name__}). Keeping the current title.", flush=True)
        return
    upsert_json(service, TITLE_PACKAGING_FILE, {
        "input_sha256": review_fingerprint(payload), "variants": result["variants"],
    }, folder)
    print(f"Saved three title alternatives to {TITLE_PACKAGING_FILE}.", flush=True)


def review_saved_episode(episode_id, *, retry_held=False):
    if not re.fullmatch(r"ep_[A-Za-z0-9_-]+_p[1-9][0-9]*", episode_id):
        raise ValueError("Enter a saved FolioCase episode ID such as ep_book_005_p1.")
    service = get_drive_service()
    root = channel_drive_root(service, find_folder)
    if not root:
        raise FileNotFoundError("FolioCase Drive folder was not found.")
    for location in ("buffer", "archive"):
        parent = find_folder(service, location, root)
        folder = find_folder(service, episode_id, parent) if parent else None
        if folder:
            break
    if not folder:
        raise FileNotFoundError(f"{episode_id} was not found in the FolioCase buffer or archive.")
    package = read_json(service, "episode.json", folder)
    if package.get("episode_id") != episode_id or package.get("generation_mode") == "trial":
        raise ValueError("The saved episode must be a matching production draft.")
    if authored_episode(package):
        print("Authored narration is reviewed in its saved production preview.", flush=True)
        return
    cost.bind(episode_id, service, folder)
    state = find_folder(service, "state", root)
    queue = optional_drive_json(service, "books.json", state).get("queue", []) if state else []
    book = next((item for item in queue if item["id"] == package["book_id"]), {})
    book = {**book, "title": package["book_title"], "author": package["author"]}
    checkpoint = package.get("editorial_review", {})
    if (retry_held and location == "buffer" and package.get("status") == "awaiting_visuals"
            and not package.get("youtube_upload") and checkpoint.get("status") == "held"):
        if not book.get("editorial_sources"):
            book["editorial_sources"] = package.get("documentary_sources", [])
        print("Retrying the primary editorial review for the held draft.", flush=True)
        if apply_editorial_review(service, folder, package, book, checkpoint.get("mode", "revise"),
                                  retry_unchanged=True):
            print("Editorial hold cleared. The next production run can prepare this draft's visuals.", flush=True)
        return
    if (location == "buffer" and package.get("status") in {"buffered", "awaiting_visuals"}
            and not package.get("youtube_upload") and checkpoint.get("claim_hold")):
        if not book.get("editorial_sources"):
            book["editorial_sources"] = package.get("documentary_sources", [])
        print("Rechecking evidence on the saved narration.", flush=True)
        if apply_editorial_review(service, folder, package, book, "report", saved=True, recheck=True):
            print("Evidence review completed. The draft can follow the normal buffer flow.", flush=True)
            if package.get("status") == "buffered" and state:
                prepare_title_packaging(service, folder, package, read_json(service, "brand.json", state))
        return
    if location == "buffer" and package.get("status") == "buffered" and not package.get("youtube_upload"):
        if not current_claim_trace(package):
            if not book.get("editorial_sources"):
                book["editorial_sources"] = package.get("documentary_sources", [])
            print("Refreshing the primary claim review for the changed buffered draft.", flush=True)
            if apply_editorial_review(service, folder, package, book, "report", saved=True) and state:
                prepare_title_packaging(service, folder, package, read_json(service, "brand.json", state))
            return
        if state:
            prepare_title_packaging(service, folder, package, read_json(service, "brand.json", state))
    primary = optional_drive_json(service, REVIEW_FILE, folder)
    run_second_review(service, folder, package, book, primary, retry=True, fallback=advisory_fallback())
