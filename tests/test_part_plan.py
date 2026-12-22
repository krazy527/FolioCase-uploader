"""Auto-split stories: each part is written to its slice of the plan and reviewed against it."""

from copy import deepcopy

import pytest

from foliocase.drafting import story_writer
from foliocase.editorial.story_review import review_story
from test_story_fiction import PILOT, story_entry, write

PLAN = {"title": "चिट्ठियों का रहस्य", "arc_question": "चिट्ठियाँ कौन भेज रहा है?", "final_payoff": "कबीर ने भेजीं।",
        "parts": [{"part": 1, "title": "पहली चिट्ठी", "summary": "मीरा को अगले दिन की चिट्ठी मिलती है।",
                   "plants": "नीली स्याही", "ends_on": "आख़िरी चिट्ठी उसकी अपनी लिखावट में है।"},
                  {"part": 2, "title": "सच", "summary": "मीरा सुराग जोड़ती है।", "plants": "",
                   "ends_on": "कबीर शहर चला जाता है।"}]}


def entry(part, ending="series_cliffhanger"):
    profile = {**deepcopy(PILOT["profile"]), "series_id": "chitthiyan_ab12cd34", "episode_number": part,
               "series_title": PLAN["title"], "ending_type": ending}
    item = story_entry()
    item["content_submission"].update(story_profile=profile, part_plan={"part": part, "of": 2, "plan": PLAN})
    return item


def test_each_part_gets_the_arc_its_slice_and_the_right_ending():
    prompts = {}
    script, *_ = write(entry(1), prompts=prompts)
    first = prompts["format_outline"]
    assert "part 1 of 2" in first and "चिट्ठियाँ कौन भेज रहा है?" in first
    assert "cliffhanger without answering the big question: आख़िरी चिट्ठी उसकी अपनी लिखावट में है।" in first
    assert "नीली स्याही" in first and "must still work alone" in first
    assert script["part_plan"]["part"] == 1 and script["part_plan"]["of"] == 2
    last = {}
    write(entry(2, "resolved"), prompts=last)
    assert "End this part on the final payoff: कबीर ने भेजीं।" in last["format_outline"]


def test_story_review_asks_whether_the_part_followed_its_plan():
    script, *_ = write(entry(1))
    questions = [row["question"] for row in review_story(script, profile=script["story_profile"])["questions"]]
    assert "Part 1 of 2: Does this part cover its planned events?" in questions
    assert any("planned cliffhanger" in row for row in questions)
    last, *_ = write(entry(2, "resolved"))
    rows = [row for row in review_story(last, profile=last["story_profile"])["questions"] if row["question"].startswith("Part 2")]
    assert [row["question"] for row in rows] == ["Part 2 of 2: Does this part cover its planned events?",
                                                 "Part 2 of 2: Does it end on the final payoff?"]


@pytest.mark.parametrize("bad", [{"part": 3, "of": 2, "plan": PLAN}, {"part": 1, "of": 4, "plan": PLAN},
                                 {"part": 1, "of": 2, "plan": {**PLAN, "parts": PLAN["parts"][:1]}},
                                 {"part": 1, "of": 2, "plan": {**PLAN, "arc_question": ""}}])
def test_broken_plans_are_refused(bad):
    with pytest.raises(ValueError, match="plan"):
        story_writer.part_plan(bad)


def test_single_episodes_are_unchanged():
    assert story_writer.part_plan(None) is None and story_writer.part_prompt(None) == ""
    script, *_ = write(story_entry())
    assert "part_plan" not in script
