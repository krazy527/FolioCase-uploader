# Quality plan

An honest review of where FolioCase stands after the December 2026 feature work, and the plan to turn it into consistently good videos. Written 22 December 2026. Current implementation state is in [status](STATUS.md); future features are in the [roadmap](ROADMAP.md); creative standards are in the [creative guide](CREATIVE_GUIDE.md).

**In one line:** the pipeline is a strong foundation, but more features will not make the videos better. Better videos now come from producing real episodes, comparing them with channels that already work, and tuning the script, voice, picture and mix.

## Where we stand

| Area | What exists | Evidence so far |
| --- | --- | --- |
| Pipeline and safety | M0-M3, review gates, exact preview approval, release recovery, series, cast and story approval, locks, history, migration | About 380 Python and 90 portal tests, all with simulated providers |
| Real production | Production runs of book episodes since December 2026 | Creator listening of the sixth episode rated it about 10-15% of the intended experience (20-30% for some elements) |
| Original fiction | Story Bible, story review, fiction Short, part plans, cast gate | Fixtures and one local encode with placeholder art and synthetic speech. No full episode with the real writer, voice and artwork yet (Phase A) |
| Audience | M3 analytics and scoped lessons | No comparable cohort yet; lessons need about 15 public Longs |

## The problems

### 1. Features have run ahead of evidence

**What:** most recent work added controls (gates, approvals, locks, toggles), each tested in isolation. The full chain (brief → writer → voice → art → mix → preview) has not been proven end to end with production providers for fiction.

**Why it matters:** a feature that is correct in a test can still produce a weak video. Problems usually appear where stages meet: a good script read badly, good art cut at the wrong word, a clear voice buried under music.

**Sign:** we cannot yet say which single change would improve a viewer's experience most.

### 2. The four things that make a video good got the least attention

Viewers judge **story, voice, picture and sound**. Most engineering went into control and safety around them.

| Quality driver | Current state | Gap |
| --- | --- | --- |
| Script and hook | Writer prompts, hook rules, story review | No measured test that the first 15 seconds hold a listener; no human rewrite pass in the routine |
| Voice performance | ElevenLabs with tone tags, mood-aware hook (new) | Voice and model not chosen by listening tests; pronunciation checked only by rules |
| Picture | FLUX images, visual pools, portraits, look check | Style and face consistency not judged on real episodes; still images with cuts and zooms |
| Sound and mix | Measured mix, ducking, effects raised by about 6 dB, loudness mastering to −13.5 LUFS (new) | Mastering not yet heard on real previews (earlier previews measured −16.5 to −19.5 LUFS); no phone-speaker listening routine |

### 3. The format has a ceiling

AI still images, narration and timed cuts make an **illustrated narrated story**. This format supports successful channels, but it is not animation. "Studio grade" for this format means:

- a hook that makes a stranger keep watching past 30 seconds;
- a voice that sounds like a person performing, not reading;
- one consistent art style with recognisable characters;
- clean, balanced sound that works on a phone speaker;
- cuts that land on the words they illustrate.

Anything beyond that (character animation, lip-sync) is a different product and is deferred in the roadmap.

### 4. Complexity has a cost

Every switch (creative modes, cast approval, shot locks, thumbnail layouts, plot embeddings, Short links…) is another path that can break and another decision for one creator. Unused options still cost maintenance and attention.

### 5. No audience feedback loop yet

Without retention data we are guessing what viewers want. M3 can measure it, but only after enough comparable public episodes.

## The plan

### Step 1 · Feature freeze (2-3 weeks)

- No new features. Allowed work: bugs, quality tuning of prompts, voice settings, mix and art, and anything a pilot episode exposes.
- Keep a short list of feature ideas instead of building them. Revisit only after Step 6.

### Step 2 · Choose one golden path

Fix one configuration and do not change it during the pilot, so differences come from content, not settings:

| Setting | Pilot choice |
| --- | --- |
| Format | Original story · Mystery / Thriller / Suspense, Hindi |
| Input | Writing brief with a chosen concept (Guided mode), or imported JSON from the AI prompt |
| Length | Standard, about 8-10 minutes, plus one adapted Short |
| Voice | ElevenLabs, one narrator voice chosen in Step 4b, cast voices for at most two characters |
| Art | One visual style suffix; portrait approval on |
| Sound | Library BGM, effects at 60-90% gain, no more than 3-4 effects per minute |
| Locks | Lock shots after the first preview |
| Thumbnail | Rotate layouts; Hindi thumbnail text written by you |

Everything else stays at its default.

### Step 3 · Produce three to five pilot episodes end to end

For each episode, run M1 → story approval → cast approval → M2 Drive Preview, then review it with this checklist before any upload:

| Check | How | Pass |
| --- | --- | --- |
| Hook | Play the first 30 seconds to someone who has not heard the story | They want to know what happens next and can say the question |
| Story | Ask them to retell it after watching | They name the goal, the conflict and the payoff |
| Voice | Phone speaker and headphones | No robotic line, no wrong pronunciation, emotion matches the scene |
| Characters | Scrub through scenes with a recurring character | Same face, age and clothes everywhere |
| Sync | Watch cuts at the marked anchors | Pictures change on the words they show |
| Sound | Phone speaker at normal volume | Every word clear; effects audible; music never covers speech |
| Short | Watch the Short alone | It makes sense and has its own payoff |
| Time | Note your own minutes per episode | Realistic for the cadence you want |

Record each episode's results, the preview code and your notes in one row of the scorecard below.

### Step 4 · Benchmark and fix by impact

Pick **two or three successful Hindi story channels** in the same genre. For each pilot, compare a reference video side by side, score both on the scorecard, and fix only the largest gap. Detailed levers:

#### 4a. Script and hook

- **Hook formula:** the first sentence states a concrete, strange situation and a personal stake; the second asks the question the episode answers. No greeting, no channel introduction before the hook.
- **Read-aloud test:** read the first scene aloud at speaking speed. Any sentence you stumble on is too long or too written.
- **Human pass:** spend ten minutes on the opening and the ending of every script in Buffer. These two parts decide retention and comments.
- **Lessons:** when a change works twice, approve it as an editorial lesson so the writer keeps doing it.

#### 4b. Voice

- **Choose the voice by listening:** render the same 60-second passage with three or four candidate ElevenLabs voices and two models (Multilingual v2 and v3) at matched loudness. Pick by ear on a phone, not by the voice name.
- **Pacing:** if lines feel rushed, slow the base delivery slightly rather than adding pauses everywhere.
- **Pronunciation:** add every mispronounced name or English word to the channel pronunciation dictionary once, so it is fixed for every future episode.
- **Cast voices:** use them only for lines that carry emotion. Too many voices in a short scene sounds busy.
- **Acting follows the mood:** set each Story Bible scene `mood` deliberately. It picks the narrator's tone (mystery, horror, danger, tragedy, tender, reflective) and how much room slow scenes get between sentences.

#### 4c. Picture

- **One style:** write one precise visual style suffix (medium, lighting, palette, lens) and keep it for every pilot.
- **Characters:** approve portraits carefully; they are the identity reference for every scene and every later series episode.
- **Variety without noise:** each scene needs at least one frame that adds information (a clue, an object, a reaction), not only a new angle on the same room.
- **Thumbnail:** write the thumbnail text yourself (two to five Hindi words that raise a question) and check the 160 px copy on a phone.
- **Narration and picture agree:** before art, read each visual prompt against its narration: the same place (inside or outside), action, named props, people and their ages, expression, and only period objects. M1's prompt review and image check catch most contradictions; read their notes in **Buffer → Scenes** and refresh any frame still flagged.
- **No presenter in fiction:** the narrator portrait stays off in fiction unless the channel turns it back on.

#### 4d. Sound and mix

- **Loudness:** YouTube plays most videos at about −14 LUFS. Previews measured −16.5 to −19.5 LUFS before 23 December 2026, so they sounded quieter than other videos. M2 now masters every Long and Short to −13.5 LUFS integrated (accepted window −15 to −12) with true peak at or below −1 dBTP. Check `audio_mix` in the preview; a `limiter_loss_lu` above about 3 in the storyboard's `loudness_master` means the mix is peaky and worth a listen. YouTube turns anything louder than −14 down, so going above −13 gains nothing there.
- **Effects:** fewer and clearer. A door, a phone or a footstep at the moment it is spoken beats a constant layer of ambience.
- **Eyes-closed check:** play the Long with the screen off. Every sound the narration names (a laugh, a clap, a bell) must be heard, and the two to four sounds the story turns on need their own moment (`room`), not a layer under the words. Mark the single biggest one as the climax. Story review lists sounds that are named but never heard.
- **Ending:** let the last line land. Fiction ends on a silent title card before the outro; keep it unless the story ends on a deliberate cut.
- **Music:** one mood per chapter; check the opening track is not the same as the last two uploads (*Sounds like recent episodes* in the preview).

#### 4e. Editing rhythm

- Aim for a visual change every 5-8 seconds in tense scenes and 10-12 seconds in quiet ones (the planner already targets this; check it in real previews).
- Use shot locks only after you are happy with a preview, so tuning still has freedom.

### Step 5 · Simplify

After the pilot, review every setting and option:

- **Keep** what you used and what changed a result.
- **Set a sensible default and hide** what you never touched (for example plot embeddings, custom Short links, manual sound directions if imports cover them).
- **Remove** anything that caused confusion and no benefit.

Fewer visible choices mean fewer mistakes and faster episodes.

### Step 6 · Let the audience decide

- Publish on a sustainable cadence (for example two Longs a week) rather than daily.
- After **10-15 public Longs**, compare in M3: first-30-second retention, average view duration and percentage, click-through rate, and the scenes where viewers leave.
- Change **one thing at a time** between comparable episodes (hook style, voice, thumbnail style) so you know what moved the numbers.
- Only then decide on new features, starting with whatever the data shows is the biggest drop-off.

## Episode scorecard

Score each pilot and its reference video from 1 (poor) to 5 (excellent).

| Episode | Hook | Story | Voice | Characters | Picture | Sound | Short | Thumbnail | Minutes spent | Biggest gap | Fix tried |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Reference 1 | | | | | | | | | — | — | — |
| Pilot 1 | | | | | | | | | | | |
| Pilot 2 | | | | | | | | | | | |

## When to build a new feature again

Build something new only if all of these hold:

1. A pilot or audience data shows a specific, repeated problem.
2. Tuning prompts, voice, art or mix cannot fix it.
3. The fix is used by the golden path, not a rare case.
4. It can be checked in a real preview, not only in tests.

## What to share for each tuning round

To make focused fixes, share: the episode ID and preview code, the scorecard row, timestamps of the worst moments, and what you would change in one sentence each. Fixes then target prompts, voice settings, mix values or image prompts first, and code only when needed.
