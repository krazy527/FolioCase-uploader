from foliocase.drafting.draft_progress import ScriptProgress
from foliocase.editorial.variation import choose_opening, compare_script, recent_episodes


def previous(number, first="दरवाज़े पर कोई खड़ा था।"):
    return {"episode_id": f"ep_{number}_p1", "script": {"scenes": [
        {"scene_id": 1, "narration": first}, {"scene_id": 2, "narration": "आधी धूप।"}]}}


def test_variation_scope_duplicates_and_refrain():
    archive = [previous(n) for n in range(15)]
    history = {"uploaded": [{"episode_id": episode["episode_id"]} for episode in archive]}
    buffered = [previous(15), previous(14), {**previous(16), "generation_mode": "trial"}]
    recent = list(recent_episodes(history, archive, buffered, "ep_14_p1"))
    assert [row["episode_id"] for row in recent] == ["ep_15_p1", *[f"ep_{n}_p1" for n in range(13, 3, -1)]]
    script = previous(17, "दरवाज़े पर कोई खड़ा था!")["script"]
    matches = compare_script(script, recent[:1], refrain="आधी धूप")
    assert [(m["field"], m["intentional"]) for m in matches] == [("opening", False), ("ending", True)]
    script["scenes"][0]["narration"] = "दरवाज़े पर कोई बैठा था।"
    assert compare_script(script, recent[:1])[0]["similarity"] == .8


def test_alternate_pinned_even_if_history_changes_on_retry():
    original = previous(2)["script"]
    original["alternate_opening"] = "चाबी भीतर से घूमी।"
    progress = ScriptProgress(None, None)
    choice = choose_opening(progress, original, [previous(1)])
    assert choice[0] == original["alternate_opening"]
    assert choose_opening(progress, original, []) == choice
    primary = original["scenes"][0]["narration"]
    assert choose_opening(progress, original, [previous(1)], primary)[0] == primary
    assert choose_opening(progress, original, [previous(1)], preference="primary")[0] == primary
