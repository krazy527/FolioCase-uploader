"""Select and buffer a FolioCase episode. This is the M1 CLI entry point."""

import argparse
import re
from pathlib import Path

from foliocase.artwork.artwork_providers import REFRESH_ASSETS, VISUAL_PROVIDER_ERRORS, check_cloudflare_artwork
from foliocase.editorial.buffer_editorial import review_saved_episode
from foliocase.pipeline.buffer_workflow import main
from foliocase.services import cost_receipt as cost
from foliocase.editorial.editorial_review import REVIEW_MODES


def cli():
    parser = argparse.ArgumentParser()
    parser.add_argument("--refresh-visuals", metavar="EPISODE_ID", help="Regenerate visuals for a buffered episode")
    parser.add_argument("--refresh-scene", type=int, help="Refresh a scene ID from the saved episode.")
    parser.add_argument("--refresh-asset", choices=REFRESH_ASSETS, help="Refresh just the thumbnail or one Short image.")
    parser.add_argument("--cloudflare-check", choices=("access", "samples"), help="Check Workers Free or render sample art.")
    parser.add_argument("--sample-output", type=Path, default=Path("cloudflare-art-check"))
    parser.add_argument("--selection-only", action="store_true", help="Rank books and save a report without drafting")
    parser.add_argument("--review-mode", choices=REVIEW_MODES, default="report")
    parser.add_argument("--mode", choices=("trial", "prod"), default="prod")
    parser.add_argument("--episode", help="Process only this pending production episode ID, outside the usual schedule.")
    parser.add_argument("--trial-episode", default="", help="Optional existing episode ID to use in a trial.")
    parser.add_argument("--review-episode", help="Review a saved episode. Use --review-mode revise to retry a held draft.")
    args = parser.parse_args()
    if args.episode is not None:
        if not re.fullmatch(r"ep_[A-Za-z0-9_-]+_p[1-9][0-9]*", args.episode):
            parser.error("Choose a valid pending episode ID for --episode.")
        if (args.mode != "prod" or args.trial_episode or args.review_episode or args.refresh_visuals
                or args.refresh_scene is not None or args.refresh_asset or args.cloudflare_check or args.selection_only):
            parser.error("Use --episode only for a production draft.")
    cost.start("m1", args.mode)
    if args.review_episode:
        if (args.mode != "prod" or args.trial_episode or args.refresh_visuals or args.refresh_scene is not None
                or args.refresh_asset or args.cloudflare_check or args.selection_only):
            parser.error("Run a saved-episode advisory review separately from trial, selection and refresh.")
        review_saved_episode(args.review_episode.strip(), retry_held=args.review_mode == "revise")
        raise SystemExit(0)
    if args.mode == "trial":
        if any((args.refresh_visuals, args.refresh_scene is not None, args.refresh_asset, args.cloudflare_check, args.selection_only)):
            parser.error("Trial drafts are separate from production refresh and selection checks.")
        from foliocase.trials.trial_pipeline import prepare_trial
        prepare_trial(args.trial_episode.strip())
        raise SystemExit(0)
    if args.trial_episode:
        parser.error("--trial-episode requires --mode trial.")
    if args.refresh_visuals and args.selection_only:
        parser.error("--refresh-visuals and --selection-only cannot be combined")
    if (args.refresh_scene is not None or args.refresh_asset) and not args.refresh_visuals:
        parser.error("A targeted refresh requires --refresh-visuals.")
    if args.refresh_scene is not None and args.refresh_asset:
        parser.error("Choose either --refresh-scene or --refresh-asset.")
    if args.cloudflare_check:
        if args.refresh_visuals or args.selection_only:
            parser.error("Cloudflare checks run separately from episode refresh and selection.")
        try:
            check_cloudflare_artwork(args.sample_output if args.cloudflare_check == "samples" else None)
        except (RuntimeError, *VISUAL_PROVIDER_ERRORS) as error:
            parser.exit(1, f"Cloudflare check failed: {error}\n")
        raise SystemExit(0)
    main(args.refresh_visuals, review_mode=args.review_mode, selection_only=args.selection_only,
         refresh_scene=args.refresh_scene, refresh_asset=args.refresh_asset, target_episode=args.episode)


# Compatibility imports for callers of the original runner.
import time
import urllib.error
import urllib.parse
import urllib.request

from foliocase.artwork.artwork_assets import refresh_buffered_visuals, upload_visuals
from foliocase.artwork.artwork_providers import (
    ASSET_STYLE, CLOUDFLARE_FALLBACK_MODEL, CLOUDFLARE_FLUX_MODEL, CLOUDFLARE_PREVIOUS_FRAME_REF,
    CLOUDFLARE_THUMBNAIL_MODEL, FLUX_MODEL, check_cloudflare_subscriptions, cloudflare_account,
    cloudflare_image_reference, cloudflare_klein_body, fetch_cloudflare_flux_image, fetch_flux_image,
    fitted_jpeg, flux_prompt, jpeg_bytes, pollinations_quest_key, resize_cloudflare_reference,
)
from foliocase.editorial.buffer_editorial import (
    EDITORIAL_RETRY_DELAY_SECONDS, MAX_EDITORIAL_SERVICE_ATTEMPTS, apply_editorial_review,
    prepare_title_packaging,
)
from foliocase.drafting.draft_generation import LEGACY_SHORT_CTA, generate_hinglish_script
from foliocase.drafting.draft_guidance import (
    CHAPTER_BRIDGE_GUIDANCE, CHAPTER_DELIVERY_GUIDANCE, DELIVERY_REFINEMENT, EDITORIAL_PACING_GUIDANCE,
    ENDING_AND_HANDOFF, LINE_DELIVERY_GUIDANCE, OPENING_AND_SPINE, OUTLINE_EVIDENCE_GUIDANCE,
    POST_INTRO_CONTEXT, PRESERVE_INTRO_BOUNDARY, PRESERVE_STORY_FLOW, SAFE_DRAMATIC_REFRAME_GUIDANCE,
    SCENE_DELIVERY_GUIDANCE, SHORT_STORY_GUIDANCE, SPOKEN_STORY_GUIDANCE, STORY_PROGRESSION,
    TITLE_REFINEMENT, UPLOAD_LANGUAGE_GUIDANCE,
)
from foliocase.drafting.draft_models import (
    GEMINI_MAX_RETRY_DELAY, GEMINI_MODELS, GEMINI_PASS_TIMEOUT, GEMINI_RETRYABLE_STATUS,
    NARRATION_REPAIR_TIMEOUT, OPENAI_OUTLINE_MODEL, OPENAI_REQUEST_TIMEOUT, OPENAI_SCRIPT_MODEL,
    OpenAIScriptError, SCRIPT_PASS_ERRORS, SCRIPT_PROGRESS_FILE, advisory_fallback, ask_gemini, ask_openai,
    script_error_detail,
)
from foliocase.drafting.draft_progress import ScriptProgress
from foliocase.drafting.draft_revision import (
    fit_episode_word_count, narration_batches, repair_cold_open, repair_narration_batch,
    repair_narration_language, revise_narration_length,
)
from foliocase.drafting.draft_validation import (
    CHARACTER_IDS, DEFAULT_THUMBNAIL_HOOK, draft_narration, evidence_guidance, merge_book_cast,
    narration_word_count, normalize_thumbnail_hook, normalized_scene_batch, scene_list,
    spoken_sentence_counts, story_spine, validate_outline, validate_outline_evidence,
)
from foliocase.services.drive_utils import (
    find_folder, get_drive_service, get_or_create_folder, list_files_in_folder, read_json, upsert_bytes,
    upsert_json,
)
from foliocase.editorial.editorial_review import build_review, reuse_review, source_excerpts
from foliocase.editorial.editorial_suggestions import run_second_review
from foliocase.drafting.episode_length import length_plan
from foliocase.drafting.episode_opening import opening_issue
from foliocase.channel.episode_queue import (
    EPISODE_PATTERN, archive_records, available_pending_episodes, choose_next_episode,
    editorial_hold_is_waiting, editorial_selection_profiles, eligible_episode_books, episode_matches,
    list_episode_folders, normalize_title, optional_drive_json, original_example_guidance,
    original_example_names, prepare_book_context, recent_buffer_records, recent_original_example_names,
    validate_example_character_names,
)
from foliocase.services.model_endpoints import ask_nvidia
from foliocase.artwork.visual_direction import VISUAL_PROMPT_VERSION


if __name__ == "__main__":
    cli()
