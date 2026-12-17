"""Generate the episode outline and resolve the writing pass boundaries."""

from foliocase.drafting.draft_models import OPENAI_OUTLINE_MODEL
from foliocase.drafting.draft_validation import validate_outline
from foliocase.drafting.episode_length import LENGTH_PROFILES, episode_length_plan, pass_boundary


def generate_outline(book, brand, progress, *, legacy, story_first, pilot, editorial_brief,
                     source_context, outline_sources, prompt_guidance):
    outline_shape = """Plan 24 scenes over 6-8 chapters with 2-4-word uppercase English headings.
Keep each beat to one short sentence and leave full narration to the writer.
Return only JSON with opening_hook, viewer_question, thumbnail_angle and scenes
(an array of 24 objects with scene_id, chapter, beat).""" if legacy else """Choose the shortest length that earns the promised answer. A single idea or straightforward story can be
Compact (8-10 minutes, 12-16 scenes, 4-5 chapters). A story with several necessary turns can be Standard
(over 10 and under 13 minutes, 16-20 scenes, 5-7 chapters). Choose Deep Dive (13-15 minutes, 20-24 scenes,
6-8 chapters) only if distinct supported developments are needed to earn the payoff. A famous or long
book alone is no reason to go longer. Every chapter advances the story. Keep each beat to one short
sentence and use sequential scene IDs from 1, with contiguous 2-4-word uppercase headings.
Return only JSON with target_minutes (a number in half-minute increments), length_reason (the specific
story scope that warrants the length), opening_hook, viewer_question, thumbnail_angle and scenes
(objects with scene_id, chapter, beat)."""
    if story_first:
        outline_shape = """Let the plot choose the number of scenes and chapters. Plan 2-24
scenes in consecutive chapters. The usual 8-15 minute profiles are planning guidance. Estimate
target_minutes honestly and explain what must happen to earn the payoff. Keep necessary decisions,
dialogue and consequences. Remove only repetition and detours. Return target_minutes, length_reason,
opening_hook, viewer_question (the explicit or implied promise), hook_strategy, book_bridge,
thumbnail_angle and scenes (sequential scene_id, chapter and distinct beat)."""
    part_num = book.get("parts_done", 0) + 1
    part_total = book.get("parts_total", 1)
    channel_name = brand.get("channel_name", "FolioCase") if brand.get("content") else "FolioCase"
    prompt = f"""
Plan a {channel_name} thriller-documentary episode about "{book['title']}" by {book['author']},
category {book['category']}, part {part_num} of {part_total}. Channel tagline: {brand['tagline']}.
{editorial_brief}
Design a cold-open dilemma, escalating chapter beats and a payoff that answers the opening question.
Anchor the outline in the book's actual ideas and use original relatable Indian examples when suitable.
{outline_shape}
{source_context}""".strip()
    return progress.run(
        "outline", prompt, lambda result: validate_outline(
            result, legacy=legacy, story_first=story_first, excerpts=outline_sources,
        ),
        model=OPENAI_OUTLINE_MODEL, timeout=120, max_output_tokens=4800,
        gemini_outline=bool(pilot) or not legacy, prompt_additions=prompt_guidance,
    )


def resolve_outline_length(progress, outline, *, legacy, story_first, opening_mode):
    if legacy:
        return None, 24, 12, ""
    if outline:
        plan = episode_length_plan(outline["target_minutes"], len(outline["scenes"]), outline["length_reason"],
                                   story_first=story_first)
    else:
        plan = progress.state.get("length_fallback")
        if not plan:
            plan = (episode_length_plan(9, 14, "One idea and a single clear example.") if opening_mode == "idea"
                    else episode_length_plan(11, 18, "A documented or fictional story with room for its key turns."))
            progress.state["length_fallback"] = plan
            progress.save()
    scene_count = plan["scene_count"]
    split = pass_boundary(outline["scenes"]) if outline else scene_count // 2
    _, _, (min_chapters, max_chapters) = LENGTH_PROFILES[plan["profile"]]
    if story_first:
        chapter_guidance = f"\nUse the outline's chapter structure across {scene_count} scenes."
    else:
        chapter_guidance = (
            f"\nUse {min_chapters}-{max_chapters} chapters total across {scene_count} scenes. "
            f"The episode is planned as {plan['profile']} at about {plan['target_minutes']} minutes. "
            "Develop each beat once. Move to a new decision or consequence instead of repeating an explanation."
        )
    print(f"Episode plan: {plan['profile']}, {plan['target_minutes']} minutes, {scene_count} scenes, "
          f"{plan['word_range'][0]}-{plan['word_range'][1]} words. {plan['reason']}", flush=True)
    return plan, scene_count, split, chapter_guidance
