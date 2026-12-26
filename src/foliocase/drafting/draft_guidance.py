"""Shared prompt guidance for Hindi storytelling and draft revisions."""

SPOKEN_STORY_GUIDANCE = """
Write for the ear, as if telling the story to one listener in the room. Let the listener notice a
concrete moment, wonder what it means, then hear what changed. Use direct address where it fits.
Use occasional grounded questions and let the story answer them.
Keep related thoughts flowing. Prefer one clear thought per phrase, with natural punctuation
and varied sentence lengths. Save ellipses for a real hesitation rather than using them for breath.
Keep all stage directions out of the spoken text.
""".strip()
SCENE_DELIVERY_GUIDANCE = """
For a scene with one clear emotional beat, optional delivery can be "curious" for a discovery,
"tense" for a dilemma, "reflective" for a realization, "tender" for a personal moment,
or "firm" for a confrontation. Make the emotion clearly audible against the chapter baseline, while
keeping explanatory scenes conversational and avoiding a shout or dramatic peak on every line.
Set at most one delivery per scene.
""".strip()
CHAPTER_DELIVERY_GUIDANCE = """
Include a chapter_delivery field in each scene. Read the chapter as a whole and choose its underlying
delivery: "calm" for an explanation, "curious" for an investigation, "tense" for a developing dilemma,
or "reflective" for a realization. Repeat the same chapter_delivery across consecutive scenes in that
chapter, including across the two halves. Make an earned question, reveal, or emotional moment noticeably
more expressive than that baseline, then return to the underlying chapter tone. Keep connected lines
flowing naturally without flattening the emotional contrast.
""".strip()
LINE_DELIVERY_GUIDANCE = """
For a moment that needs a clear change of expression within a scene, optionally add line_delivery
as an array with up to two objects. Each object has "start" (copy the first 4-8 words of a complete
sentence exactly from narration), "tone" ("curious", "reveal", "tense", "reflective", "tender",
"firm", "urgent", "tearful", or "chuckle"),
and "sentences" (1-3 consecutive sentences from that start). Use one sentence for a single line or
up to three for a thought that spans a paragraph. Give each cue a unique starting phrase, and keep
the spans separate. Leave most lines in the chapter's underlying mood. Keep all cues out of narration.
""".strip()
DELIVERY_REFINEMENT = """
Keep the narrator's identity and natural speaking range stable across a chapter. Mark only one or two
earned turns, such as a discovery, a question, a confrontation or a quiet realization. Make each marked
emotion clearly more expressive than the chapter baseline (roughly 20-50% more emphasis and energy),
then let plain explanations settle back. Keep connected sentences flowing and directions, markup and
audio tags out of spoken text.
""".strip()
STORY_PROGRESSION = """
Write for someone hearing about this book for the first time while looking away from the screen.
Follow one central question and one answer. Each scene should add one concrete step to that answer.
Build the chapters in a causal order: establish what someone wants, show the decision or idea,
show its consequence, then explain what that consequence changes. Use this as a story rhythm across
chapters, not a spoken formula repeated in each chapter. Give a short spoken bridge at real
chapter changes so the listener hears why the next step follows. Skip recaps that add nothing.
Introduce a person by their role before using their name alone. If time or place changes, say so once.
Use familiar spoken Hindi, one thought per sentence, and brief sentences when the idea is new.
Explain a necessary English term in everyday Hindi at first use. When a concept is abstract,
show one concrete example before stating the principle. Reuse the same example if it carries the
argument forward. Avoid stacks of names, side stories, unexplained terms and chains of questions.
Keep an invented illustration and the book's storyline separate. At any switch, identify which
story the listener is hearing. Do not use one character's experience to claim that another person
felt the same thing, or turn one example's outcome into a rule about everyone.
Build suspense from a real choice or consequence. Use plain, direct reactions and simple cause
and effect instead of vague claims that something shocking is about to happen.
""".strip()
OPENING_AND_SPINE = """
Return a story_spine object with question, answer and handoff as short strings. question is the ONE
viewer-facing question spoken in the hook, answer is the plain takeaway the ending will earn, and
handoff is the specific consequence by the end of Scene 12 that makes Scene 13 necessary.
Keep the spine out of the narration as labels. Deliver the idea naturally in the story.
""".strip()
POST_INTRO_CONTEXT = """
In Scene 1, set hook_sentence_count to 1 or 2, the number of complete spoken sentences
that finish the cold open. Put a natural stop there for the short FolioCase bumper.
Immediately after that sentence boundary, write a context bridge of one or two short sentences
(about 14-22 words total). Start from the decision or surprising detail the listener just heard.
Name the book or the main person only as needed to orient them, then say what question this story
will answer or why the answer matters. Follow the bridge with the first real event or example
in the same scene. This should feel like continuing the story at a comfortable pace.
Avoid a second greeting, author biography, a list of topics, restating the hook, or asking for a
subscription here. The Short reuses the same audio without a bumper, so the transition must also
flow naturally as continuous speech. Scene 2 should advance the situation; skip a second introduction.
""".strip()
PRESERVE_INTRO_BOUNDARY = """
If rewriting Scene 1, preserve the number of opening hook sentences and keep the brief
context bridge immediately after them. Start the story right after that bridge.
""".strip()
ENDING_AND_HANDOFF = """
Begin Scene 13 with the direct consequence of the last first-half beat. Remind the listener of
only the one detail needed to follow it. Follow the story spine and let each later chapter earn
the answer with an example, a consequence or a useful counterpoint.
In the final scene, return to the opening decision or image, answer the opening question plainly,
and explain it with one practical takeaway or inference. Let this payoff finish before any viewer
question. Do not add a second main lesson, a new character, or a new mystery at the end.
""".strip()
PRESERVE_STORY_FLOW = """
Keep the opening stake and question, the causal handoff between the scenes, and any plain-language
explanation. Preserve who did what and why. When adding length, deepen the current example or
consequence; avoid extra characters, extra terminology and filler recaps. Keep the final answer direct.
""".strip()
CHAPTER_BRIDGE_GUIDANCE = """
At a chapter change, open the incoming scene with one natural spoken bridge if the listener
needs it. Carry over the specific decision, unanswered question, or result from the last
scene and make clear why the next chapter follows. If time or place changes, or a real
event gives way to an illustrative example, orient the listener before adding new detail.
Then continue the action. Keep it clear even with the screen off; the chapter card,
page-turn sound, and music cannot explain the transition. Skip a bridge when the action
already continues clearly. When revising scenes, preserve an existing useful bridge.
""".strip()
UPLOAD_LANGUAGE_GUIDANCE = """
Also return youtube_description_hi and youtube_description_en as two separate strings.
Each must contain the same two short sentences, on separate lines: first the episode's concrete
situation, then what the viewer will learn. Keep each block below 300 characters.
For youtube_description_hi use natural Hindi entirely in Devanagari, including names if used.
For youtube_description_en use natural English entirely in Roman script; no Romanized Hindi.
Return short_title_en (under 65 characters) as a catchy all-English title rooted in the opening.
Use the English version for short_title as well. Leave hashtags, timestamps and credits to the uploader.
""".strip()
EDITORIAL_PACING_GUIDANCE = """
Give each next scene a different job. Once an example shows the point, move to a decision,
obstacle, new evidence or payoff rather than explaining it again. Vary the visuals with a real
place, person, or interaction when the scene supports one; save object close-ups for telling details.
Keep emotion, tension, shot_type and the copied visual_anchor in the final scene JSON whenever they
fit the narrated beat.
Use familiar spoken Hindi and say what changed before explaining why. End the narration on the
story payoff or one specific viewer question. The separate outro speaks the channel tagline.
""".strip()
TITLE_REFINEMENT = """
For youtube_title, use the recognizable short book title and a brief, concrete promise or dilemma
earned by the episode. Save the full bibliographic subtitle for the description. Keep the separate
Hindi title hook concise and avoid repeating the same phrase in both fields.
""".strip()
SHORT_STORY_GUIDANCE = """
Alongside scenes 13-24, return short_story as three objects with scene_id and narration, and
short_story_title_en as an all-English title under 65 characters. Build a standalone Short with
a concrete hook, a turn, and one payoff. Choose three distinct scenes in chronological order
from the complete episode. Copy one or two consecutive complete sentences verbatim from each
selected scene, 6-34 words per beat and 36-78 words total. Each beat must contain Devanagari.
Choose sentences a listener can follow without the long-video intro or any missing setup. Keep
the source scene's on-screen example disclosure and exact factual attribution. The uploader adds its own CTA.
""".strip()
OUTLINE_EVIDENCE_GUIDANCE = """
Return hook_evidence and evidence_gaps arrays, and an evidence array inside each scene entry.
For each sourced assertion used in that beat, give claim (what the beat can say including qualifiers),
source_id, and passage (an exact contiguous excerpt from that source). Include meaningful figures
and named actions only when supported. Leave the relevant evidence array empty for wholly original
examples or analysis without factual assertions. In evidence_gaps record the omitted or qualified
details and what evidence would be needed. Keep these fields as planning data. The final transcript
and release copy still go through claim trace and editorial review.
""".strip()
SAFE_DRAMATIC_REFRAME_GUIDANCE = """
This is an automatic recovery from an unsupported detailed retelling. Keep the entertainment
value: build a vivid, distinctly original Indian fictional scenario with escalating stakes,
secrets, reversals, emotional conflict and a satisfying payoff. Do not copy, reenact, or invent
events from the book, and do not use its characters as participants in the fictional scenario.
Frame the book connection as FolioCase's interpretation of a broad question, not as a claim
about a specific scene or what the author intended. Label the scenario as fictional before it
begins and keep that framing in the hook, Short, description and visuals. Keep health, legal and
financial choices dramatic without presenting them as professional advice or factual guidance.
""".strip()
