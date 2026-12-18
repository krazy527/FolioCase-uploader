# Creative guide

Editorial and production standards for every FolioCase episode. The writer prompts, review checks and scorecards follow these rules. How to run the tools is in [operations](OPERATIONS.md); how releases are checked is in [testing](TESTING.md).

## North star

A first-time Hindi-speaking viewer should understand the situation without prior context, care about what the character wants, follow cause and effect, feel the intended emotion and receive a satisfying payoff. The video should feel directed, not like unrelated AI images over generic narration.

- The opening creates an immediate question, dilemma, surprise or stake.
- The narrator sounds human, present and weighty, varying to fit the moment without being theatrical by default.
- Characters speak for themselves in distinct, believable voices.
- The picture changes when the story changes; each image supports the current beat.
- Sound makes actions and places tangible and supports dialogue rather than competing with it.
- Hindi is conversational Devanagari with familiar vocabulary.
- The episode keeps the detail it needs; it is never cut or padded to hit a word count.
- Light and tone follow the story. Dark is one option, not the default.

“90–110%” is an ambition for emotional involvement and craft, not a loudness target. Contrast, restraint, silence, warmth and relief make the high points land. The goal is never more effects, louder audio, darker images or faster cuts for their own sake.

## Production defaults

- One story spine per episode. Start with a concrete hook, orient with a context bridge and answer the hook clearly at the end. Each scene advances the same question.
- Conversational Hindi in Devanagari with occasional English names and terms in Roman script, identical in script, TTS input and captions.
- The standard ElevenLabs route uses Raju and Viraj as narrators with book or category overrides. Keep the voice consistent across Long, Short and outro.
- Keep the Visual Bible, character references, thumbnail text space and vertical Short framing. The story supplies subjects, setting and action; category styling controls camera, lighting and palette.
- Narration leads the mix. Keep cues sparse and check timing on a rendered sample.
- Reuse saved passes, voices and images when inputs are unchanged. Add no required paid service. Keep optional data sources useful when they are missing.

## Choosing a format

Before each episode decide six things:

1. **Audience** — who watches, in which language, and what they already know.
2. **Purpose** — what the viewer should understand, feel or be able to do, in one sentence. The opening and ending are judged against it.
3. **Material** — topic, verified sources, original script, licensed text, poem, recording or footage, and what may change.
4. **Format** — story, reading, demonstration, analysis, conversation, poem or custom. Genre and mood are separate choices; horror is a tone, not a channel template.
5. **Delivery** — language, expected length, the purpose of Long and Short, narrator, captions, release policy and cost limit. The final duration comes from measured narration.
6. **Uncertainty** — when two formats fit equally, show a recommended and an alternate treatment. Mark missing evidence or rights explicitly.

Spoken language, on-screen script and metadata language are resolved independently. For another language, have a native speaker check pronunciation, line wrapping, voice and subtitles in a pilot.

One source can support different treatments. For an old audio cassette:

| Format | Opening and progression | Voice, picture and sound | Test of success |
| --- | --- | --- | --- |
| Family drama | Mother asks to skip her favourite song; the reason is heard at the end. | Close voice, hands close-up, tape hiss, music drop on the reveal. | The listener understands her choice without explanation. |
| Supernatural fiction | A voice continues after the tape stops; first clue and explanation connect. | Room perspective, delayed reaction, one justified whisper or piano accent. | Fear comes from information and dialogue stays clear. |
| Poetry | Enter on the poem's first line; each refrain return changes meaning. | Author's line breaks, held frames, natural breath, optional silence. | The listener follows meter and the last line. |
| Kids story | A child recognizes three household sounds and records their own. | Age-fit language, predictable level, playful sound, no jump scare. | The child can repeat the action; audience setting and human review confirmed. |
| Book commentary | Explain a supported idea about memory through the cassette example. | Attribution, short evidence card, spoken explanation. | The book's claim and the creator's example stay distinct. |
| Cleared reading | Start from the approved passage with attribution. | Text-faithful voice, restrained cuts, optional accompaniment. | The spoken passage matches the approved edition. |
| Documentary | When and where the recording was made and what could be verified. | Clip provenance, date card, reconstruction label, neutral score. | The viewer can tell evidence from uncertainty. |
| Tutorial | Play before and after, then show the steps. | Screen recording, cursor focus, matched-level A/B, no BGM during the demo. | The viewer can reproduce the steps. |
| Interview or custom | The guest's relevant line or the creator's starting point. | Speaker attribution, original footage, meaningful pauses. | The edit does not change the speaker's meaning. |

A new format first uses existing input types, structures, media tools and checks through a creator preset. A new capability (for example screen-recording ingest) needs a tested module. Unsupported media is never silently replaced with AI stills. Verify every new format on a private sample first.

## The production team

Each role makes a specific decision. One model call may cover several; deterministic checks need no model.

| Role | Decision | Hands on | Weak result |
| --- | --- | --- | --- |
| Producer | Brief, audience, format, source boundaries, locks and budget. | One-line promise, must-keep list, prohibited changes, output plan. | Flag only missing essentials. |
| Research editor | Separates fact, quote, interpretation, reconstruction and fiction; records source scope. | Claim-to-source links and unresolved points. | Remove, qualify or hold unsupported claims. |
| Writer | Proposes 2–3 genuinely different angles with first line, central change and ending. | The selected angle and why. | Drop paraphrases of the same idea. |
| Outline editor | For each scene: what the viewer knew, what changes, why the next scene is needed. | Ordered scenes, payoff, rough timing and an independent Short idea. | Merge repeated explanation; introduce context earlier. |
| Dialogue and language editor | Reads the script aloud for clauses, attribution, pronunciation, point of view and transitions. | Clean spoken text with separate performance notes. | Show the exact before/after; suggestions only on locked text. |
| Continuity editor | Character, wardrobe, prop, location and timeline consistency. | Story Bible and scene state. | Flag conflicts for revision. |
| Director | What the audience sees and hears first at each key moment and when its meaning changes. | Speaker, intent, action, framing, continuity, music and silence cues. | Replace a generic pan with a specific action, evidence or intentional hold. |
| Narrator and cast | Auditions representative lines for phrasing, breath and emotion. | Approved voices, takes and measured turns. | Alternate take for a wrong pronunciation or flat line. |
| Picture and sound editors | Align shots, captions, ambience, music and effects to the speech timeline. | Independent Long and Short cuts with timing and fallback reports. | Rebuild only the affected range. |
| YouTube editor | Title, thumbnail, first promise, description, chapters, credits and Short match the cut. | Review package with mobile thumbnail and playback links. | Revise a misleading line or crop. |
| Reviewer | Watches as a viewer, then inspects flagged timestamps. | Keep, adjust or block, and the exact approved package. | Send the issue back to the owning role. |
| Audience editor | Turns reliable analytics and feedback into scoped, reversible lessons. | Observations and proposed lessons. | Keep sparse data in manual review. |

### Director's one-scene brief

Save four answers before a scene. For the cassette example:

| Question | Decision |
| --- | --- |
| What does the viewer believe now? | The song on the recording matters most. |
| When does that change? | When the mother asks to skip it. |
| Which detail must wait for the end? | Whose name “रानी” is and why that voice matters to her. |
| Which edit would ruin the moment? | An explanatory flashback before the name, the answer in the thumbnail, or loud music on the name. |

### Keeping the script natural

- One main choice or relationship per story; every new character has a clear job. A tutorial prioritizes its task and a poem its central image or rhythm.
- Use the words the speaker would say. Manage Devanagari dialogue, familiar English terms and pronunciation hints separately. Setting details come from the character's life, not the same chai, train or village in every story.
- Spoken edit: “माता जी ने मुझसे अनुरोध किया कि मैं गीत के पश्चात का अंश सुनाऊँ।” becomes, in her words, “गाना आगे कर। उसके बाद वाला हिस्सा सुनना है।” A real account uses a direct quote only when the exact words are available.
- Remove a scene in your head. If understanding, emotion, proof and rhythm survive, shorten or merge it.
- Let the last line land before any CTA. The format decides whether a CTA belongs; a locked poem keeps its last verse.

## Hook

No fixed hook length or template: a 10-word hook can work and so can a 50-word hook if every line deepens the question. Choose from 15 approaches and vary wording, order and register:

1. **Immediate crisis** — the moment something is about to go wrong.
2. **Impossible choice** — two costly options.
3. **Unanswered consequence** — an action whose result is withheld.
4. **Contradiction** — two facts that should not fit.
5. **Countdown or deadline** — what happens when time runs out.
6. **A revealing object** — a receipt, key, letter or empty shelf.
7. **A startling result** — the outcome first, then how.
8. **A small clue with large stakes.**
9. **A human reaction** — fear, anger, relief or disbelief before the cause.
10. **A promise under pressure** — a want and its obstacle.
11. **A reversal** — what seems certain, then the fact that changes it.
12. **A mystery with fair clues** — a concrete puzzle the episode answers.
13. **A vivid before-and-after.**
14. **A direct challenge** — predict a specific decision, never a generic “imagine”.
15. **A consequence-first question** — who pays the price, then why.

Rules:

- Never announce fiction in the spoken hook (“कल्पना करो”, “सोचिए”, “एक काल्पनिक…”). Put the required disclosure in a short on-screen card at the right moment, and never imply invented events are historical or sourced.
- Factual, consequential or attributed claims keep their evidence and source checks. Creative freedom changes presentation, not what can be asserted.
- The hook's question links to the outline and the final payoff.
- Do not reject an effective hook for exceeding an arbitrary 20–25 words; cut only repetition or setup that adds no curiosity.

## Book bridge

Choose one of five transitions after the hook rather than one fixed formula: **source reveal** (the book as the origin of the documented account), **theme bridge** (the dilemma connects to the book's idea), **character-to-idea**, **question-to-source** and **evidence-first** (context before the title). Keep it short when the story is moving. Original examples are distinguished by the disclosure card and context, never presented as events from the book.

## Narrator

- One recognizable narrator identity with a wide emotional range: curiosity, urgency, warmth, disbelief, grief, dry humor, relief and quiet reflection.
- Direction belongs to meaningful beats, not whole scenes. Emphasis, pace, pitch, energy, breath and pauses can change within a scene. Tag intent per important line (“maa normal dikhne ki koshish kar rahi hai”), not every sentence.
- Pivotal lines get more presence. Test voice and model settings first; EQ, compression and gain are finishing tools. Avoid distortion, clipping, harshness, mud and a uniformly booming voice. Emotional impact is not volume.
- Reduce seams: match loudness, noise floor, room tone, pace and fades; avoid sudden changes in perceived distance. Audition a retake with the previous and next line.
- Replace book-reading pauses with purposeful breath; keep a pause when suspense, grief or comprehension needs it.
- Captions follow the actual words and final edit. A wording change regenerates captions and timing.
- Keep provider, voice, model, fallback, timing and mix in preview metadata so a result can be reproduced.
- Before changing global processing, audition an expressive-but-grounded, a restrained and a high-energy take of the same 20–40 second passage at matched loudness, then choose per beat.
- Cinematic narration is a सूत्रधार who sets the mood, brings the listener into the predicament and talks directly to the viewer in a grounded documentary or podcast register. Openings project above the bed without clipping.
- Pronunciation: keep a channel dictionary and episode exceptions for names, dates, acronyms, regional words and numbers. Phonetic hints never appear on screen; captions keep the approved wording.

## Characters and dialogue

- Give a character the line when it carries their decision, reaction, question or relationship change. The narrator guides and never explains every emotion twice.
- Keep a small, consistent cast distinguished by identity, cadence, pitch range, texture, age impression and behavior, not just volume or pitch.
- Keep voices recognizable across scenes and Long, Short and pickups. Any provider or voice switch carries an explicit fallback note.
- Dialogue is concise spoken Hindi grounded in what the character knows, their age and region. Never invent quotes for real people or present reconstructions as recordings.
- Tie delivery to the immediate feeling: fear can be breathless or restrained, anger controlled, relief soft. Do not shout every emotional line.
- Handoffs leave enough separation for comprehension without dead air. Check speakers are distinguishable on phone speakers.
- When a character voice is unavailable, record the fallback and prefer a clear narrator paraphrase over an unintelligible imitation.
- Performance cues (`[hold]`, `[beat]`, `[gasp]`, `[dramatic pause]`, shocked, whispering, suspense, breathless, scared, angry, sarcastic) are stored separately from the spoken text and never reach speech, captions or transcripts. Long holds and gasps need a story purpose and a bounded duration. An earned repetition is authored first: `"दस लाख? [hold] इतने पैसे कहाँ से आएँगे?"`.

## Picture

- Plan several visual beats where narration supplies meaningful changes; a quiet beat may hold. Never impose one number per scene.
- Build shots from the measured timeline. Attach each to a sentence, action, reaction, reveal or object with its time and source asset.
- When narration moves to a new action, place, reaction or object, do not leave an unrelated image on screen; use a new image, a meaningful reframe or a motivated transition. A crop is not a new action.
- Use inserts and details (hands, tools, letters, money, doors, phones, food, documents) when they add information. Props are blank unless text is sourced and reviewed.
- Preserve identity, wardrobe, setting geometry, period and continuity. Reuse a previous frame only for intended continuous action in the same place and time.
- Review holds approaching 10–15 seconds in active beats; 15–20 seconds of unchanged still in an active scene needs a reframe or new image. A cut follows the beat, never a timer. Slower holds are right for cards, reveals and performance.
- Keep crops, captions, cards and avatar areas inside the Long and Short safe zones; check the rendered frame.
- Vary light and palette: daylight, warm interiors, neutral documentary, colorful public spaces and justified night scenes.
- When an image cannot be generated or verified, use an intentional crop, a local card or scene artwork and record the reason. Never leave a stale frame silently.

| Decision | The editor needs | Review check |
| --- | --- | --- |
| Continuity | Character, clothing, location, time, light direction and prop positions. | Did an open door close without reason? |
| Shot choice | Establishing for geography, close-up for decisions, insert for proof, reaction for consequence. | What new information does the shot add? Is the action visible? |
| Asset reuse | Saved base, crop, fresh detail and creator footage with purpose. | Was the refreshed M1 image reused in M2? Why was extra art generated? |
| Rhythm | Measured phrases, pauses, turns and planned holds; sound may lead or trail the picture. | Does a reveal leak early? Is every frame the same zoom? |
| Captions and graphics | Phrase-aligned text, contrast, names and labels, Hindi matras, vertical safe area. | Readable on a small phone without pausing? Do face, subtitles and badges overlap? |
| Long and Short | The complete Long progression; the Short's own opening, context, turn and resolution in a checked vertical composition. | Does a first-time Short viewer understand references? Does the crop cut a clue or disclaimer? |

Time the performance first, then match saved artwork, and order a fresh detail only when a crop cannot show the action.

## Sound

- Plan from the scene's actions and objects: phone, footsteps, chair, latch, paper, coins, machine, traffic, room tone, weather. Build a curated, licensed or original library of roughly 50–100 useful effects over time with category, source, duration, license and intended use; it is a library target, not a quota.
- Use a small number of motivated layers per beat: ambience, one foreground action and a restrained accent when earned. Record each selected, skipped or unavailable cue with its anchor and reason.
- Sync effects to the resolved beat and cut. If timing is uncertain, omit or place conservatively rather than over dialogue.
- Keep dialogue intelligible: duck effects and music, protect important words and check on phone speakers and headphones.
- Silence is a choice. Do not put a whoosh, boom or hit on every cut. Cue count is not a quality score; a quiet poem can have none.
- Expand the local library first; add Drive assets only when licensing, attribution, retrieval and caching are clear.

| Layer | Placement | Controls |
| --- | --- | --- |
| Speech | Narration, cast and approved recordings set the reference level. | Voice lock, take, pause, pronunciation, line retry. |
| Ambience | Continuous low room, street, rain or fan bed, smoothed at location changes. | Space, intensity, fade, off. |
| Foley | Keys, cloth, pen or footsteps aligned to the action. | Audition, replace, offset, gain. |
| Music | Enters, dips, changes or stops by emotional purpose, tempo and dialogue density. | Auto, saved track, uploaded MP3, preset, scene silence. |
| Impact and texture | A limited accent on a justified reveal or transition. | Intensity ceiling, allowed sounds, cooldown, mute. |
| Silence | Space for an answer, punchline, demo or reaction. | Start, end, voice-only or room tone. |

Show **requested → matched → placed → heard in review** for both cuts, each skip with a reason (missing anchor, unavailable asset, overlap, quiet lock or cap). If every requested cue was skipped, warn at the top of the preview with the first repair action. A missing optional effect never stops the render; a missing locked MP3 asks for a valid replacement. Every licensed or external music and effect asset needs documented rights and attribution.

## Language and clarity

- Simple spoken Hindi in Devanagari with familiar English words; avoid unnecessarily Sanskritized or difficult phrasing and explain unavoidable terms.
- The story makes sense without knowing the book. Introduce people, stakes, relationships, time, place and concepts when the viewer needs them.
- Connect with Indian audiences through relevant context and familiar situations, not forced names, stereotypes or invented cultural details.
- Preserve the book's argument; a local analogy is labeled as an analogy.
- Every scene advances the central question, adds a fact, action or decision, or gives time to feel a consequence.

## Length

- Never compress a meaningful story or pad it to hit a number. Let the outline propose the length the evidence, actions, character changes and payoff need.
- Too long: remove duplicated explanation, repeated stakes or detours. Too short: add supported context, a missing decision, a transition or a clearer consequence.
- Runtime profiles are planning guidance and safeguards. A measured runtime outside the range is flagged for review, not silently cut.
- Expanded scenes keep source anchors and claim tracing; creative freedom never invents a fact, quote, source or book detail.

## Ending

Choose one of seven closing patterns only when it fits: warm invitation, question-led, next-story promise (without promising an unsupported release), takeaway callback, community voice, quiet reflective close, energetic close (a harmless recurring callback is also possible, never a false character endorsement). The payoff comes before the CTA. The CTA never interrupts the last emotional beat, overstays or sounds identical every time. Keep the destination correct and captions synchronized.

## Cinematic story treatment

- Aim for roughly 90% story, suspense, decision, consequence and emotion and at most 10% direct teaching, without losing required disclaimers, context or payoff. The insight emerges from what a character tries, loses, discovers or changes.
- Write direct viewer hooks in the scene's voice, for example “भुगतान अगले हफ़्ते आएगा। किराया कल देना है। मीरा अब किस पैसे से दुकान बचाएगी?”. Ask about a choice, clue or consequence the viewer can follow.
- Give scenes a micro-hook at the midpoint or end: a fresh question, a contradictory clue, an unexpected cost, a decision or a partial answer, with its payoff scene recorded. Merge a scene with no new turn.
- Each chapter can follow an emotion curve: setup, rising pressure, peak, relief, next question. Give the listener room after a peak.
- Effects tie to beats with an ID, trigger or anchor, offset, duration and priority. Foley covers actions that happen or are clearly implied. At a shock or reversal choose one accent (impact, riser, reverse cymbal or heartbeat) or a motivated stack of room tone, one action and a short impact, leaving the reveal word clear. Ambience and BGM can change at the emotional turn with short fades.
- Category registers: fiction uses its world's choices; biography, history and crime build tension through sourced chronology with real accounts in the narrator's voice; business dramatizes a decision and its stakes; psychology and philosophy show an idea through one relatable choice; science builds curiosity around a testable question; family stories favor empathy and agency; health and finance qualifications stay calm without effects.

## Original fiction

### Channel identity

The channel identity is **Mixed Hindi Fiction**. Each episode has an explicit primary genre and treatment, while the channel keeps a recognizable production identity. Keep separate fields: `format` (initially `original_story`), `genre`, optional `subgenre`, `tone` (how the story speaks), `mood` (a scene's atmosphere) and `audience_profile`. Horror is never hard-coded as the channel's identity. Children's content is not mixed with general-audience suspense; genuinely child-directed stories use the Children’s story format, Made for Kids, and preferably a separate channel.

Initial visual direction is cinematic illustrated storytelling: AI scene artwork with purposeful reframing, expressive narration, dialogue, ambience, foley, music and sound design. Continuous character animation and lip-sync are separate future capabilities.

### Writing original fiction

- Natural Devanagari spoken Hindi with English names and terms where natural; no formal Hindi, literal translation, generic introduction or repeated moral.
- One coherent story spine with cause and effect between scenes. No filler scenes for runtime.
- Characters speak when their own words carry a decision, reaction or relationship change, fitting their age, knowledge, region and situation.
- Every opening promise has a documented payoff. Creator-locked wording is preserved exactly. Script, direction and visual metadata live in separate fields.
- Every scene records location and time, point of view, who is present, what the viewer knows at the start, what changes, intention and obstacle, the new clue, action, decision or consequence, the question leading to the next scene, setup and payoff links, a duration range and candidate visual and sound beats.

### Mystery / Thriller / Suspense

Writer instructions:

- Open on a concrete anomaly, decision, threat, consequence or specific question.
- Establish the protagonist's immediate goal and what can be lost.
- Reveal information in a deliberate order. Every clue is visible or audible before the solution uses it.
- Distinguish clue, suspicion and confirmed fact. Red herrings are plausible and never cheat the viewer.
- Escalate through consequences, decisions or new information, not only louder music or darker images.
- The protagonist's choices affect the outcome.
- Resolve the central promise clearly; ambiguity only when intentional and emotionally meaningful. No moral paragraph after the payoff.
- Keep the twist out of the title, thumbnail, opening and Short unless it is the deliberate hook.

Subgenre notes: detective mysteries reason from fair clues the viewer also receives; psychological thrillers build pressure from perception, memory and choice with a grounded explanation; supernatural mysteries define one coherent rule early and never break it; crime thrillers show the consequences of each move without glamorizing violence or giving imitable instructions; domestic suspense finds the threat in ordinary routines and relationships; survival suspense makes the danger physical with a clear way to fail.

Mystery review questions:

1. Can a first-time viewer state the central mystery?
2. Does the protagonist have a clear reason to investigate or respond?
3. Are clues introduced before the reveal uses them?
4. Does each important clue have a source scene and a payoff scene?
5. Are red herrings fair and distinguishable from missing information?
6. Does the reveal explain the key events without an unearned new fact?
7. Does the ending answer the opening promise?
8. Is the story materially different from recent channel episodes?

Thriller and suspense review questions:

1. Is there a meaningful stake or deadline?
2. Does pressure increase through events or decisions?
3. Does the audience understand what happens if the protagonist fails?
4. Are pauses and silence used deliberately?
5. Do edits preserve important information and avoid revealing a twist early?

These are review questions, not a formula; a quiet psychological mystery may need no ticking clock.

### Genre rollout

| Order | Genre | Story promise | Review emphasis |
| --- | --- | --- | --- |
| First (enabled) | Mystery / Thriller / Suspense | A question, danger, clue or decision whose answer matters. | Fair clues, escalating stakes, comprehensible reveal, payoff. |
| Next | Horror / Supernatural | An unsettling event with a coherent rule or mystery. | Atmosphere, restraint, coherent rules, no jump-scare padding. |
| Next | Emotional / Family / Relationship drama | A relationship or choice changes how a character sees someone. | Believable motivation, emotional progression, earned ending. |
| Next | Sci-fi / Fantasy / Adventure | A problem shaped by an unusual world, ability or technology. | Consistent world rules, stakes, understandable exposition. |
| Later | Comedy / Slice of life / Romance / Historical | A distinct character-led experience. | Timing, tone, historical and real-world claim boundaries. |

Enable a genre only after its writer instructions, review questions, sample stories, scene-direction guidance and private acceptance fixture exist.

### Standalone Short

A fiction Short has its own first-second hook, the minimum context for a first-time viewer, one clear conflict or question, a distinct turn, reveal or emotional beat and a mini-payoff, with an optional natural link to the Long. It is never a random vertical crop of the Long or an unexplained cliffhanger fragment. Adapted lines must preserve story facts, character voice and continuity and get their own narration, captions and review.

## Variation

Each new episode needs one meaningful new creative decision while the series stays recognizable. Recurring characters, a poem's refrain and an approved brand sound are intentional repeats.

| Area | Compare | On a close match |
| --- | --- | --- |
| Idea | Topic, angle, conflict, setting, relationship, reveal, takeaway. | Explore the topic with fresh evidence or another point of view. |
| Script | First lines, scene order, bridge, metaphor, repeated explanation, ending, CTA. | Change the opening event or point of view; synonyms do not make a scene fresh. |
| Voice | Opening pace, emphasis pattern, number of voices, pause style. | Same narrator, different intent and phrasing. |
| Picture | First frame, camera distance, shot order, palette, image similarity, transitions. | Fresh action or composition, or an intentional static frame. |
| Sound | Track, opening music, sound family, repeated samples, impact placement. | Different arrangement, alternate recording or silence. |
| Packaging | Title structure, thumbnail text, pose, layout, the Short's opening. | Foreground a different genuine detail while keeping the promise. |

Compare against the channel's own recent history (last ten published and active buffered drafts), excluding the current episode and its retries. Check rights, accuracy, format fit, audience and locks first; among equally strong plans prefer the less repeated one. Show matched passages and an explainable suggestion (“3 of the last 5 used the same piano intro; keep music off until the first dialogue?”) with **Apply**, **Keep for series** or **Try another**. Example: if the last two episodes went phone call → shocked close-up → bass hit, show the missed-call count first, keep only room tone after the call and delay the reaction. Weak similarity is never a publish blocker. A similarity score is a prompt to look, not proof of plagiarism or originality.

## Packaging

- Three title candidates with distinct, truthful promises; two or three thumbnail concepts with a clear subject readable on mobile; thumbnail text only when it adds information.
- Description in natural Hindi or Hinglish with credits and disclosures; chapters only when they help and do not spoil a mystery; accurate language, category, audience and synthetic-media declarations.
- A pinned comment prompt that invites a genuine response without engagement bait. Long and Short metadata are separate.
- Packaging never reveals a twist unintentionally, misrepresents the story or promises a scene that is not in the cut.
- Test one major variable at a time; never change title, thumbnail, opening and length together and claim to know the cause.

## Originality, rights and policy

- Keep the brief, selected concept, outline, revisions and creation receipts. Compare ideas at premise, conflict, character, clue and reveal, scene order and ending levels, not just wording. Flag close matches for a human; series callbacks and recurring characters are declared exceptions. Every episode needs a meaningful new creative decision; scripts that only swap names, places or adjectives are not acceptable.
- Keep rights references for creator-authored and licensed material, and provenance, license and credit for music, effects, artwork and external media. No copyrighted characters, franchise worlds, scripts or dialogue without rights. AI output is not automatically free of third-party concerns. Fiction stays clearly distinct from claims about real people or events.
- Avoid mass-produced, repetitive or minimally varied uploads; keep human review and creative choice visible. Apply YouTube's altered or synthetic content disclosure where realistic synthetic media depicts real people, places or events; disclosure never replaces rights, originality or quality review. Recheck current [monetization](https://support.google.com/youtube/answer/1311392), [synthetic content](https://support.google.com/youtube/answer/14328491) and [YouTube Partner Program](https://support.google.com/youtube/answer/72851) policies before public launch and before any monetization automation.

## Worked example

A locked 28-second Hindi scene with a locked narrator and editable direction (illustrative timing):

> नानी की एक ही रिकॉर्डिंग बची थी। माँ ने कहा, “गाना आगे कर।”
>
> मैंने पूछा, “ये तो तुम्हारा सबसे पसंदीदा गाना था?”
>
> “हाँ। उसके बाद वाला हिस्सा सुनना है।”
>
> टेप में बर्तन खनके। “रानी, दूध उबल रहा है!”
>
> माँ हँस पड़ीं। “अब कोई मुझे रानी नहीं बुलाता।”

| Time | Picture | Narration and sound |
| --- | --- | --- |
| 00–05 s | Finger on the play button, mother out of frame; the hand stops at “आगे कर”. | Conversational narrator, matter-of-fact request, soft button click. |
| 05–11 s | First sight of her face; hold the reaction a beat. | Mild surprise in the question, a short precise answer. |
| 11–17 s | Reel fast-forward, stop, normal speed. | Brief transport sound, room tone; music drops so the next word is clear. |
| 17–21 s | On “रानी”, look at the mother; flashback optional. | One light utensil clink; distinct tape texture; no impact on the name. |
| 21–28 s | Hold on the smile; cut after the final reaction. | The smile is heard; the last line stays dry, then a little room tone. |

Review: is “रानी” clear in audio-only playback, and is the cassette-mother relationship clear muted? If the clink masks the name, move only that cue earlier or softer and A/B at the same level; approved voice, text and shots are reused. A possible title is “माँ ने अपना पसंदीदा गाना क्यों छोड़ दिया?” with a thumbnail of the cassette and a finger paused on fast-forward. The Short gets its own resolution, and the moment is not stretched to fill time.
