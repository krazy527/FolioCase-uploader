# FolioCase · Adaptive video production plan

**Status** — Local implementation and verification in progress · Updated 18 December 2026 · Original baseline `2422c60`

**Goal** — Creator ek topic, source ya apni script de. System pehle samjhe ki kis audience ko kya dikhana, samjhana ya mehsoos karana hai. Usi decision se writing, performance, shots, music, sound effects, edit aur YouTube packaging niklein. Creator kisi bhi important choice ko lock kar sake aur final cut dekh kar decide kar sake ki kya badalna hai.

Section 1 original baseline dikhata hai. [Implementation progress](ADAPTIVE_PROGRESS.md) mein available controls, checks, current limitations aur pending sign-off dekhein. Is plan ke baaki examples aur acceptance goals proposed hain.

| Agar aap dekhna chahte hain | Yahan se shuru karein |
| --- | --- |
| Abhi kya hai aur pehle kya badlega | [Current workflow](#1-current-workflow) · [Delivery order](#11-delivery-order) |
| Kitna budget aur kitne sessions lagenge | [Episode budget](#episode-budget-and-headroom) · [Effort estimate](#implementation-effort) |
| Ek hi idea har channel par kaise alag banega | [Format selection](#2-format-selection) · [Worked example](#4-worked-example) |
| Writer se final YouTube cut tak ka process | [Creative workflow](#3-creative-workflow) · [Picture and sound](#5-picture-and-sound) |
| Kya repeat ho raha hai aur mere haath mein kya hoga | [Variation](#6-variation) · [Creator controls](#7-creator-controls) |
| Code, Drive, approvals aur testing | [Code and data](#8-code-and-data) · [Review and release](#9-review-and-release) · [Learning](#10-learning) · [Acceptance tests](#12-acceptance-tests) |

## 1. Current workflow

| Stage | Aaj code kya karta hai | Agla improvement |
| --- | --- | --- |
| M0 + portal | Drive ke `state/brand.json` mein identity, palette, voice, content, audience aur publishing settings rakhta hai. | Channel ke creative defaults, series exceptions aur episode decisions alag rakhein. |
| M1 · generated | Book selection, Hindi/Hinglish outline, hook aur book bridge, script checkpoints, evidence review aur artwork. Recent category, theme aur invented names ki checks hain. | Format ke hisaab se outline aur review select karein. Har topic ke liye book ya fictional example ki zarurat hataayein. |
| M1 · authored | `original_story`, `poetry`, `kids_story` aur `custom` mein supplied words preserve hote hain. Intake chapter, narration aur visual prompt leta hai. Abhi sabhi ko `opening_mode=fiction` aur `visual_basis=illustrative` milta hai. | Authored lecture, poem aur fiction ki treatment alag ho. Words badle bina speaker, pauses, visuals aur sound cues add kar sakein. |
| M2 | Measured narration par Long aur Short, timed storyboard, captions, music override, cinematic effects, preview scorecard aur upload receipts milte hain. | Planned aur actual result ek saath dikhein. Weak line, shot ya mix ko independently fix kar sakein. |
| M1 → M2 artwork | Shared image budget, per-scene visual pools aur dialogue par saved image reuse available hain. | Review mein planned, reused, skipped aur extra frames ka breakdown dikhayein. |
| M3 | Comparable Longs ke observations aur editor-approved lessons alag hain. Refill prompt abhi Hinglish book channel assume karta hai. | Har format ke liye relevant suggestions aur review questions hon. Authored-only channel mein automatic book refill band ho. |
| Channel isolation | Ek installation apne selected Drive root aur credentials ko use karti hai. | Pehle ek installation mein multiple formats. Shared installation se multiple accounts chalana [separate rollout](CHANNEL_WORKFLOW_PLAN.md) hai. |

**Pehli priority** — Ek authored scene ko bina uske words badle direct, audition aur repair kar paana. Pilot mein check karein ki saved image reuse hui, requested sound sahi waqt par suna aur approval test ne wahi video select kiya.

## 2. Format selection

### Har episode se pehle chhe decisions

1. **Audience** — Kaun dekh raha hai, kis language mein, aur usko pehle se kitna pata hai? Indian audience ke liye bhi city, age, context aur familiarity alag ho sakti hai.
2. **Purpose** — Viewer end mein kya samjhe, mehsoos kare ya kar paaye? Ek sentence mein likhein. Isi se opening aur ending judge hongi.
3. **Material** — Topic, verified sources, original script, licensed narration, poem, recorded voice ya footage mein kya available hai? Kya badal sakte hain?
4. **Format** — Story, reading, demonstration, analysis, conversation, poem ya custom structure. Genre aur mood alag choose karein. Horror ek tone ho sakti hai, poore channel ka fixed template nahi.
5. **Delivery** — Language, expected length, Long/Short ka purpose, narrator, captions, release policy aur cost limit resolve karein. Actual duration narration measure karne ke baad hi final ho.
6. **Uncertainty** — Do formats equally suitable hon to ek recommended treatment aur ek alternate dikhayein. Missing evidence ya rights ko explicitly mark karein. Unclear creative preference ke liye editable default kaafi hai.

**Language selection** — Spoken language, on-screen script aur metadata language independently resolve karein. Hindi ke liye Devanagari check, diction aur font tests usi language profile mein rakhein. Kisi aur language ke pilot mein uske native speaker se pronunciation, line wrapping, voice aur subtitles verify karein.

### Ek hi source, alag creative decisions

Maan lijiye input mein ek purani audio cassette hai. Neeche wale options direction samjhate hain. Real output mein details supplied material se aayengi.

| Format | Opening aur progression | Voice, picture aur sound | Success ka test |
| --- | --- | --- | --- |
| Family drama | Maa apna favourite gaana skip karwati hai. Aakhir mein uski wajah sunai deti hai. | Close voice, hands ka close-up, tape hiss, reveal par music drop. | Listener bina explanation ke maa ki choice samajh paaye. |
| Supernatural fiction | Tape rokne ke baad bhi ek aawaz jaari rahe. Pehle clue aur final explanation ka relation ho. | Room perspective, delayed reaction, ek justified whisper ya piano accent. | Dar scene ki information se aaye aur dialogue clear rahe. |
| Poetry | Poem ki pehli line se entry. Refrain ka har return meaning badle. | Author ke line breaks, held frame, natural breath, optional silence. | Sunne wala meter aur last line follow kar paaye. |
| Kids story | Bachcha ghar ki teen aawazein pehchane. End mein apni recording banaye. | Age-fit language, predictable level, playful sound and response, no jump scare. | Bachcha action repeat kar sake. Audience setting aur human review confirm hon. |
| Book commentary | Memory par book ke ek supported idea ko cassette ke example se samjhaayein. | Attribution, short evidence card, spoken explanation. | Book ka claim aur creator ka example distinguish ho. |
| Cleared reading | Approved passage se shuruaat. Section aur reader attribution preserve karein. | Text-faithful voice, restrained cuts, optional accompaniment. | Approved edition aur spoken passage ka match ho. |
| Documentary | Recording kab aur kahan bani, aur kaunsa detail verify ho saka? | Actual clip ka provenance, date card, reconstruction label, neutral score. | Viewer evidence aur uncertainty pehchaan sake. |
| Tutorial | Pehle recording ka before/after sunaayein, phir actual steps dikhaayein. | Screen recording, cursor focus, matched-level A/B, demo ke dauran BGM off. | Viewer steps reproduce karke difference sun sake. |
| Interview or custom | Guest ki relevant line ya creator ka defined starting point. | Speaker attribution, original footage, meaningful pauses. | Edit se speaker ke meaning ya context mein badlav na aaye. |

**Naya format kaise add hoga** — Existing input types, structure, media tools aur checks se kaam chale to creator web se preset save kare. Nayi capability, jaise screen recording ingest ya multi-camera sync, ke liye tested module add karein. Unsupported media ko AI stills se silently replace na karein. New format ko pehle private sample mein verify karein.

## 3. Creative workflow

Har role ek specific decision leta hai. Ek hi model call multiple decisions de sakti hai. Jahan saved data ya deterministic check kaafi hai, extra model request ki zarurat nahi.

| Step | Kaam | Agle step ko kya milega | Weak result par action |
| --- | --- | --- | --- |
| 1 · Producer | Brief, audience, format, source boundaries, locks aur budget check kare. | One-line promise, must-keep list, prohibited changes, output plan. | Sirf missing essential input flag kare. |
| 2 · Research editor | Fact, quote, interpretation, reconstruction aur fiction alag kare. Source ka supported scope record kare. | Claim-to-source links aur unresolved points. | Unsupported claim remove, qualify ya review ke liye hold kare. |
| 3 · Writer | Open brief par 2-3 genuinely different angles propose kare. Har option ka first line, central change aur possible ending dikhaye. | Selected angle aur selection reason. Locked script par direct reading plan. | Same idea ke paraphrases ko eliminate kare. |
| 4 · Outline editor | Har scene ke liye likhe ki pehle kya pata tha, ab kya badla aur next scene kyun chahiye. | Ordered scenes, payoff, rough timing aur Short ka independent idea. | Repeated explanation merge kare. Zaroori context pehle introduce kare. |
| 5 · Dialogue and language editor | Script bol kar clauses, attribution, name pronunciation, point of view aur transitions check kare. | Clean spoken text aur separate performance instructions. | Exact line ka before/after dikhaye. Locked text par suggestion only. |
| 6 · Director | Har key moment mein decide kare ki audience pehle kya dekhegi, kya sunegi aur kis waqt uska meaning badlega. | Speaker, intent, action, framing, continuity, music aur silence cues. | Generic pan ya reaction ko specific action, evidence ya intentional hold se replace kare. |
| 7 · Narrator and cast | Representative lines ka audition, phrasing, breath aur emotion test kare. | Approved voice references, audio takes aur measured turn times. | Galat pronunciation ya flat line ka alternate take banaaye. |
| 8 · Picture and sound editors | Actual speech timeline par shot, caption, ambience, music aur effect align karein. | Long aur Short ke independent cuts, timing aur fallback report. | Sirf affected range aur uske dependent outputs rebuild karein. |
| 9 · YouTube editor | Title, thumbnail, first spoken promise, description, chapters, credits aur Short ko final cut se match kare. | Review package with mobile thumbnail and playback links. | Misleading line ya crop revise kare. |
| 10 · Reviewer | Viewer ki tarah dekhe, phir flagged timestamps inspect kare. | Keep, adjust ya block decision aur exact approved package. | Issue ko owning step tak wapas bheje. |

### Director ka one-scene brief

Ek scene shuru karne se pehle chaar short answers save karein. Cassette wale example mein writer, director aur editor inhi answers ko follow karenge.

| Question | Decision |
| --- | --- |
| Viewer abhi kya maan raha hai? | Recording mein gaana hi sabse important hoga. |
| Uski soch kab badlegi? | Jab maa gaana skip karne ko bolegi. |
| Kaunsi detail end tak bachaani hai? | “रानी” kiska naam hai aur maa ke liye woh aawaz kyun important hai. |
| Kaunsa edit is moment ko kharaab karega? | Naam se pehle explanatory flashback, thumbnail mein answer, ya naam par loud music. |

### Script ko simple aur natural kaise rakhein

- Story ke liye ek main choice ya relationship rakhein. Har naye character ka kaam clear ho. Tutorial mein primary task aur poem mein central image ya rhythm ko priority dein.
- Conversational Hindi mein wahi words use karein jo woh speaker bolta hai. Devanagari dialogue, familiar English terms aur pronunciation hints ko alag manage karein. Setting ki details character ki life se aayein. Har kahani mein wahi chai, train ya gaon ka example zaroori nahi.
- **Spoken edit ka example** — “माता जी ने मुझसे अनुरोध किया कि मैं गीत के पश्चात का अंश सुनाऊँ।” Dialogue mein yahi baat maa ke words mein aa sakti hai. “गाना आगे कर। उसके बाद वाला हिस्सा सुनना है।” Real account mein direct quote tabhi use karein jab exact words available hon.
- Script ke beech se ek scene hata kar dekhein. Agar understanding, emotion, proof ya rhythm par koi farq nahi pada, us scene ko shorten ya merge karein.
- Last line ke baad viewer ko moment absorb karne dein. CTA ka wording, timing aur zarurat format se decide ho. Locked poem ka last verse preserve rahe.

## 4. Worked example

**Original Hindi scene · 28-second private sample**

Creator ne wording aur narrator lock kiye hain. Direction editable hai. Yeh illustrative timing hai, rendered result ka claim nahi.

> नानी की एक ही रिकॉर्डिंग बची थी। माँ ने कहा, “गाना आगे कर।”
>
> मैंने पूछा, “ये तो तुम्हारा सबसे पसंदीदा गाना था?”
>
> “हाँ। उसके बाद वाला हिस्सा सुनना है।”
>
> टेप में बर्तन खनके। “रानी, दूध उबल रहा है!”
>
> माँ हँस पड़ीं। “अब कोई मुझे रानी नहीं बुलाता।”

| Sample time | Director aur picture edit | Narration aur sound |
| --- | --- | --- |
| 00-05 s | Play button par ungli, maa frame ke bahar. “आगे कर” par haath rukta hai. | Narrator conversational. Maa ki request matter-of-fact. Soft button click. |
| 05-11 s | Pehli baar maa ka face. Reaction ko ek beat hold karein. | Sawal mein mild surprise. Maa ka response chhota aur precise. |
| 11-17 s | Reel fast-forward, stop, phir normal speed. | Brief transport sound, room tone, music gradually drops. Agli line ka first word clear rahe. |
| 17-21 s | “रानी” par maa ko dekhein. Flashback optional hai. | बर्तन ki ek halki khanak. Tape voice ka texture distinct ho. Naam par koi impact nahi. |
| 21-28 s | Smile par hold. Final reaction ke baad cut. | Smile voice mein sunai de. Final line dry rahe, uske baad thodi room tone. |

**Review** — Audio-only playback mein “रानी” clear sunai diya? Muted playback mein cassette aur maa ka relation samajh aaya? Agar bartan ke sound ne naam mask kiya, sirf us cue ko earlier ya softer karke same volume par A/B play karein. Approved voice, text aur shot reuse hon.

**Packaging** — Possible title “माँ ने अपना पसंदीदा गाना क्यों छोड़ दिया?” Thumbnail mein cassette aur fast-forward par ruki ungli. Short ko apna emotional resolution mile. Agar longer story mein aur kuch meaningful nahi hai, is moment ko duration fill karne ke liye stretch na karein. Current Long duration rules tab tak apply rahenge jab tak proposed format-specific delivery support ready nahi hota.

## 5. Picture and sound

### Voice direction

- **Casting** — Language aur voice availability check karein. Same passage ke neutral, intimate aur intense takes matched loudness par sunaayein. Creator voice lock kare to Long, Short aur pickups mein identity consistent rahe.
- **Performance** — Har important line ke liye intent likhein, jaise “maa normal dikhne ki koshish kar rahi hai”. Pace, pause aur emphasis us intent ke hisaab se vary hon. Har sentence ko emotional tag dene ki zarurat nahi.
- **Pronunciation** — Names, dates, acronyms, regional words aur numbers ke liye channel dictionary aur episode exceptions rakhein. Synth ke phonetic hints screen par na dikhein. Captions mein approved wording aur meaning preserve ho.
- **Continuity** — Retake se pehle previous aur next line bhi sunaayein. Voice distance, breath, room tone, pace aur level match karein. Unsupported voice direction ya fallback ko actual provider aur affected line ke saath dikhayein.

### Visual direction and edit

| Decision | Editor ko kya milna chahiye | Review check |
| --- | --- | --- |
| Scene continuity | Character, clothing, location, time, light direction aur prop ki before/after position. | Agle shot mein khula darwaaza bina reason band toh nahi hua? |
| Shot choice | Establishing view for geography, close-up for a decision, insert for proof, reaction for consequence. | Naya shot kya nayi information deta hai? Kya actual action visible hai? |
| Asset reuse | Saved base frame, crop, fresh detail shot aur creator footage ka source aur intended purpose. | M1 ki refreshed image M2 mein reuse hui? Extra generation ka reason kya tha? |
| Cutting rhythm | Measured phrases, pauses, emotional turns aur planned holds. Zarurat par agle scene ki sound picture se pehle ya previous line cut ke baad continue ho. | Reveal jaldi leak toh nahi hua? Har frame par identical zoom toh nahi? |
| Captions and graphics | Phrase-aligned text, readable contrast, separate names/labels, Hindi matras aur vertical safe area. | Small phone par bina pause kiye padh sakte hain? Face, subtitle aur evidence badge overlap toh nahi? |
| Long and Short | Long ka complete progression. Short ki apni opening, context, turn aur resolution, with a separately checked vertical composition. | First-time Short viewer reference samajhta hai? Crop se clue ya disclaimer toh nahi kata? |

Production order mein pehle performance time karein, phir saved artwork inventory match karein. Missing action ke liye crop sufficient na ho tabhi fresh detail shot order karein. Ek hi scene mein multiple assets ka purpose storyboard mein visible ho.

### Full sound design

| Layer | Placement | Creator controls |
| --- | --- | --- |
| Speech | Narration, cast aur approved recording ko reference level maan kar baaki mix set karein. | Voice lock, take, pause, pronunciation, retry line. |
| Ambience | Room, street, rain ya fan ka continuous low background. Location change par smooth transition. | Space, intensity, fade aur off. |
| Foley | Haath se chabi girna, kapde ki rustle, pen ya footsteps ko actual action se align karein. | Asset audition, replace, timing offset, gain. |
| Music | Scene ka emotional purpose, tempo aur dialogue density dekh kar enter, dip, change ya stop karein. | Auto, saved track, uploaded MP3, preset, scene silence. |
| Impact and texture | Reveal par limited accent, distant whisper, low rumble ya piano sting sirf jab scene justify kare. | Intensity ceiling, allowed sounds, cooldown, mute. |
| Silence | Answer, punchline, demo ya reaction ko space dein. Intentional quiet range mark karein. | Start, end, voice-only ya room tone. |

**Cinematic SFX reference** — Current Long ki limit measured duration ke saath badhti hai. 8 min par 35, 12 min par 55 aur 13 min se 80 tak. Cinematic Short ka cap 3 hai. Regular scene-level Long path alag hai aur maximum 4 cues leta hai. Authored input mein sirf BGM choose karne se cinematic cues nahi bante.

Proposed sound editor mein **Off, Light, Natural, Cinematic** options hon. Dense cinematic scene mein requested actions cover karein. Quiet poem mein zero effects valid hain. Cue count quality ka score nahi hai.

1. Spoken phrase, speaker, occurrence aur intended action se cue attach karein. Same phrase do baar ho to dono timestamps preview mein dikhayein.
2. Measured turn se position nikalein. Anchor edit hone par stale cue ko re-match karein. Ambiguous cue ko review mein dikhayein, random time par na bajaayein.
3. Speech, reveal aur quiet regions protect karein. Suspense silence aur contrast se build karein. Loud transients ko control karein aur encoded output par peak check karein.
4. Dono cuts ke liye **requested → matched → placed → audible in review** dikhayein. Har skip ka reason ho, jaise missing anchor, asset unavailable, overlap, quiet lock ya cap. Planned cue ke liye render log aur human listening alag evidence hain.
5. Agar saare requested cues skip hue, preview ke top par warning aur first repair action dikhayein. Optional missing foley par baaki episode render ho sake. Explicitly locked MP3 missing ho to valid track select karne ka option dein.

## 6. Variation

**Target** — Har naye episode mein ek meaningful naya creative decision ho. Har similarity pakadne ki guarantee nahi hai, isliye creator ko match aur alternate saath mein dikhayein. Audience ko series pehchaan bhi aaye. Recurring character, poem ka refrain aur approved brand sound intentional repeats ho sakte hain.

### Kin cheezon ko compare karna hai

| Area | Compare karein | Close match par kya badal sakta hai |
| --- | --- | --- |
| Idea | Topic, angle, conflict, setting, relationship, reveal aur takeaway. | Same topic ko fresh evidence ya different point of view se explore karein. |
| Script | First lines, scene order, book bridge, metaphor, repeated explanation, ending aur CTA. | Opening event ya point of view badlein. Sirf synonyms se scene fresh nahi lagega. |
| Voice | Opening pace, emphasis pattern, number of voices aur pause style. | Same narrator ko different intent aur phrasing dein. |
| Picture | First frame, camera distance, shot order, palette, image similarity aur repeated transition. | Fresh action, composition ya intentional static frame choose karein. |
| Sound | Track ID, opening music, sound family, repeated sample aur impact placement. | Same mood mein different arrangement, alternate recording ya silence. |
| Packaging | Title structure, thumbnail text, facial pose, layout aur Short ka starting passage. | Alag genuine detail foreground karein. Viewer promise intact rahe. |

### Selection and retry rules

1. Usi channel ki recent history padhein. Pilot mein last 10 published episodes aur active buffered drafts se start karein. Current episode, uska Short aur usi ke retries ko exclude karein. Series aur deliberate reprises tag karein.
2. Pehle rights, source accuracy, format fit, audience aur creator locks check karein. Eligible plans mein clarity aur emotional relevance compare karein. Equally strong options mein less repeated treatment prefer karein.
3. Exact normalized opening, ending aur asset IDs match karein. Near-duplicates ke liye key phrases aur scene summary compare karein. Same script ke andar bhi repeated point, picture aur sound loop check karein. Hindi/English script differences ke liye reviewer ko matching passages dikhayein.
4. **Example** — Pichhle do episodes mein phone call → shocked close-up → bass hit tha. Naye topic mein bhi phone hai. Screen par missed-call count pehle dikhaana, call ke baad sirf kamre ki halki aawaz rakhna aur reaction late dikhana ek meaningful alternate ho sakta hai.
5. Ek explainable suggestion dikhayein, jaise “Last 5 mein 3 baar same piano intro. Is baar first dialogue tak music off rakhein?” Creator **Apply**, **Keep for series** ya **Try another** choose kare.
6. Candidate aur selection reason save karein. Normal retry par wahi choices reuse hon. **New variation** sirf selected unlocked part ka naya version banaaye. Auto repair ka starting budget ek targeted pass ho, uske baad best available take aur remaining note dikhayein.
7. History kam ho to available material ke basis par choose karein. Suitable asset sirf ek ho to reuse ka reason dikhaayein. Weak creative similarity ko publish blocker na banaayein. Existing duplicate-upload protection preserve rahe.

## 7. Creator controls

### Roz ka workflow

**Queue → Brief → Direction → Preview → Fix or approve**. Roz ke run mein sirf input, format, target audience, tone aur review choice dikhayein. Saved defaults already filled hon. Advanced panels zarurat par khulein.

| Mode | Creator ka role | Automation |
| --- | --- | --- |
| Auto | Brief aur stable defaults set kare. | System best-fit plan choose kare aur existing release policy follow kare. |
| Guided | Opening, sample voice aur representative scene compare kare. | Selected options pin karke baaki episode complete kare. |
| Manual | Script, line, shot, soundtrack, effect ya title lock kare. | Unlocked details fill kare aur mismatch report kare. |

Creative mode aur publishing permission separate rahenge. Auto select karne se required approval skip nahi hoga.

| Portal area | Normal controls | Advanced controls |
| --- | --- | --- |
| Channel | Language, audience, formats, brand kit, narrator, publishing mode. | Pronunciation dictionary, allowed assets, cost ceiling, variation preferences, series-specific defaults. |
| Queue | Topic, sources, exact script ya improve-my-draft choice. | Must-include, avoid list, named characters, recurring motif, original media aur credits. |
| Direction | Opening alternatives, story order, pacing, mood. | Scene purpose, speaker, pauses, camera, reference image, continuity notes. |
| Sound | Audio sample, music picker, effect density, silence. | Per-cue play, move, gain, replace, mute aur voice-only playback. |
| Episode review | Long/Short player, jump to issue, compare A/B, approve selected title. | Change log, cost, actual provider, reuse report, restore prior draft, scene-specific repair. |
| History | Recent similarities aur previous releases. | Repeated pattern allow karein, lesson approve karein, decision undo karein. |

**Override order** — Channel defaults → format → series → episode → scene → line or cue. Explicit lock lower level par bhi effective rahe. Unlock karne par affected assets aur likely cost pehle dikhayein. Har setting ke saath source aur **Reset to inherited** ho. **Is episode mein rakhein** aur **Channel default banaayein** separate actions hon. Rights, audience, channel identity aur already started release ko creative override bypass nahi kar sakta.

**Manual Actions** — Full direction Drive mein save ho. Web par eligible episode, scene, music aur saved options dependent dropdowns mein aayein. GitHub se same saved decisions episode ID se load hon. Current M2 `background_music` mein blank saved choice rakhta hai, `auto` reset karta hai aur `horror_piano` ya exact MP3 explicit choice hai. UI mein **Use saved** aur **Automatic** separate labels rahen. Naye controls ke liye dozens of workflow inputs add karne ki zarurat nahi.

**Repair example** — Scene 6 mein word galat pronounce hua. Creator word select kare, corrected pronunciation sune, phir **Apply to this line** choose kare. System changed speech unit aur affected timestamps dikhaye. **Save to dictionary** alag action ho. Dusre buffered episodes aur already approved package untouched rahen.

## 8. Code and data

### Ek shared production plan

M1 creative intent save kare. M2 usi version ko measured audio aur available assets ke saath resolve kare. Dono records alag rahein taaki creator dekh sake ki direction aur actual cut mein kya farq aaya.

| Location under channel Drive root | Status | Responsibility |
| --- | --- | --- |
| `state/brand.json` | Existing, extend | Active presets, episode defaults aur optional creative settings references. Secrets deployment mein hi rahein. |
| `state/books.json` | Existing, extend | Legacy queue IDs preserve karein. New entry mein input kind, format, brief, sources, rights aur creator locks ho sakte hain. Portal generic label **Content queue** rakhe. |
| `state/creative_presets.json` | Proposed | Versioned format defaults, available structures, stage options, series exceptions aur review questions. |
| `state/creative_history.json` | Proposed | Channel-scoped compact summaries keyed by episode ID. Published rows archive se rebuild ho sakein. Active drafts separately read karein. |
| `buffer/<id>/episode.json` | Existing, extend | Current script, resolved content profile, selected plan reference and digest. Legacy records mein new fields optional. |
| `buffer/<id>/production_plan.json` | Proposed | Resolved creative choices, input references, alternatives, locks, version aur stable scene/line IDs. Exact wording script mein rahe. |
| `timed_storyboard.json` and Short storyboard in the episode folder | Existing, extend | Actual shot, speaker, caption and cue timings, intended ID, fallback and skip reason. |
| `buffer/<id>/production_review/` | Existing | Exact candidate media, approval options aur preview QA. Editable reviewer notes alag rakhein taaki comment se approval digest change na ho. |
| `state/history.json`, `archive/`, `trials/` | Existing | Upload receipts, finished work aur isolated trial data. Trial edits aur trial history production defaults ko update na karein. |

**Example of a proposed plan fragment** — Yeh future handoff ka sample hai. Current Drive config ke liye copy-paste input nahi hai.

```json
{
  "schema_version": 1,
  "revision": 3,
  "format": "original_story",
  "input_kind": "authored",
  "language": "hi",
  "promise": "Understand why the mother skips her favourite song",
  "locks": ["spoken_text", "narrator"],
  "beats": [
    {
      "id": "scene_02_beat_04",
      "line_id": "scene_02_line_07",
      "intent": "Recognise the childhood nickname",
      "shot": "Hold on the mother's reaction",
      "music": "off",
      "cues": [
        { "kind": "utensil_clink", "anchor": "बर्तन खनके", "occurrence": 1, "priority": "optional" }
      ],
      "protect_words": ["रानी"]
    }
  ]
}
```

Cue kind illustrative hai. Available library aur renderer capabilities validate karke hi select karein. Missing optional sound ka reason record ho. Plan ka revision, source hash aur selected assets ke checksums verify karke staged files likhein, phir active reference update karein. Do editors same revision save karein to second save ko diff aur reload option mile.

### Code ownership

Use the [module guide](MODULE_GUIDE.md) for current entry points. Neeche existing packages ke andar proposed changes hain.

| Owner | Change | Boundary |
| --- | --- | --- |
| `channel/` | Profile resolver aur preset registry. Language, audience, format, genre aur provider capability validate kare. | Default book profile purane queue entries handle kare. Brand names aur channel-specific copy Drive mein rahein. |
| `drafting/` | Separate outline, spoken text, authored import aur performance planning. Common scene IDs expose kare. | Poem ko book bridge aur tutorial ko fiction opening inherit na ho. |
| `editorial/` | Format review, evidence, variation comparisons aur editor decisions. | Suggestions, required holds aur approved lessons ke separate records. |
| `artwork/`, `audio/`, `video/` | Plan ko asset requests mein convert karein. Actual media ke saath provenance aur timing return karein. | Provider response approved script ya channel settings mutate na kare. |
| `pipeline/`, `services/` | Stage orchestration, plan persistence, cache ownership, retries aur spend receipts. | Existing launchers, mode flags, filenames aur checkpoints compatible rahein. |
| `publishing/`, `trials/` | Preview validation, release resume aur private comparison. | Trial assets production approvals ke liye eligible na hon. |
| `web/` and Actions | Same field definitions, preset validation fixtures aur effective settings summary use karein. | Browser, CLI aur scheduled run same saved inputs par equivalent decisions lein. |

Format ka interface chhota rakhein. Input validator → outline or text import → scene plan → review rules → delivery requirements. Code mein reusable capabilities ho. Creative choices validated data se aayein. Ek format add karne ke liye unrelated renderer branches edit na karni padein.

### Rebuild scope

| Change | Reuse | Recompute and review |
| --- | --- | --- |
| Portal theme or reviewer comment | Entire media and preview | UI only. |
| One spoken line | Unaffected voice units aur relevant saved images | Changed speech unit, timing, dependent captions, downstream cue positions, affected cuts and preview. |
| One picture | Script, narration aur unrelated art | Affected shots, thumbnail or Short if referenced, then preview. |
| Music or SFX | Script, speech, images aur unchanged picture track where possible | Affected mixes, credit lines, encoded output, audio QA and preview. |
| Reviewed title option | Saved media | Existing title-specific approval code use karein. New unreviewed copy needs fresh packaging review. |
| New channel defaults | Existing locked episode snapshot | New episodes use new version. Buffered work par explicit re-apply aur diff ho. Release ke waqt current account aur required policy dobara check ho. |

Render-affecting plan changes ko preview fingerprint se bind karein. Legacy episodes ke liye empty defaults se bhi old digest change na ho. Normal cache hit par new paid request zero honi chahiye. Approved ya uploaded release ko edit karne se pehle current lock enforce karein.

## 9. Review and release

### Final MP4 ko kaise judge karein

| Check | Automated evidence | Human playback |
| --- | --- | --- |
| Story or task | Promise, scene purpose, payoff and source links. | First-time listener ek sentence mein outcome, feeling ya steps bata paaya? |
| Voice and mix | Intended vs delivered speaker, timing joins, encoded LUFS, true peak, loudness range, unexpected silence aur skipped cues. | Phone speaker par quiet words clear hain? Headphones par cuts, harsh peaks ya repeating music distracting toh nahi? |
| Picture | Decode, ordered timestamps, black intervals, duplicate frames, holds aur image provenance. | Action actual frame mein hua? First, middle aur last sequence ek hi duniya ke lagte hain? |
| Captions | Cues in bounds and ordered, transcript alignment, protected words, line overflow. | Devanagari, names aur line breaks readable hain? Spoken reveal pehle se screen par toh nahi? |
| Publication | Title option, 160 px thumbnail, description, chapters, credits, audience, destination channel aur both cut IDs. | Thumbnail click karne ke baad first scene expected content deta hai? Short standalone samajh aata hai? |

Review ka first pass **audio only**, second **muted picture and captions**, third **full Long + Short** ho. First-time format pilot mein phone aur headphones dono par listen karein. Har adjustment ke saath timestamp, issue, proposed correction aur before/after result save karein. Overall AI score se weak scene hide na ho.

**Example review note** — “00:18.4 · Short · बर्तन की आवाज़ में ‘रानी’ दब गया। Cue ko 250 ms pehle shift karke same volume par dobara suno.” Actual offset playback se decide karein.

### Kya run rokega

- **Keep** — Approved ya intentional choice. Example mein deliberate silence ko preserve karein.
- **Adjust** — Flat line, repeated composition, missing optional effect ya weak title. Preview accessible rahe aur targeted repair offer ho. Optional creative issues ke liye endless retries na hon.
- **Block** — Existing rights, evidence, duration, audience, invalid media, stale approval ya wrong-account condition apply ho to exact reason, affected stage aur recovery action dikhayein. Missing explicit creator lock ke liye valid replacement ya unlock maangein.

| Run | Expected behavior |
| --- | --- |
| Trial | Private free-resource path, same creative intent, provider differences visible. One scene ya full episode. Production state aur publication untouched. |
| Drive Preview | Targeted episode ya eligible queue item. Full production render path aur Drive review package. YouTube upload zero. |
| Production | Same rendering decisions. Current channel release policy, private mode, required review, authorship aur audience rules respected. |
| Approve saved preview | Exact episode, title code, source fingerprint aur media verify karein. Saved package release ho. Fresh generation ya creative override na ho. |
| Partial retry | Existing Long video ID reuse karein. Short uske baad. Caption recovery original video par chale. Archive aur history duplicate na hon. |

Current Long + Short behavior preserve karein. Future mein Short-only, Long-only ya different duration profiles tab enable karein jab unke separate receipts, review rules, scheduling aur retry tests ready hon.

## 10. Learning

- M3 refill ko channel ki allowed input types se drive karein. Authored-only mein creator submissions ka wait ho. Generated channel ke liye relevant angles, available evidence aur repeated ideas ka summary aaye.
- Analytics ko same format, language, approximate duration aur comparable launch window mein dekhein. Long aur Short separately evaluate karein. Reach ke saath CTR, opening retention, average percentage viewed, key scene exits aur review notes include karein.
- Existing Long observations ka first-week window aur 15 public Longs par editorial reassessment preserve karein. Repeated evidence aur sample thresholds apply rahen. Naya format ya sparse data ho to manual review useful rahe.
- Retention dip ke timestamp par script, shot change, music, CTA aur missing context inspect karein. Dip ko automatically kisi ek cause ka proof na maanein. Next comparable pilot mein ek primary change test karein.
- **Example experiment** — Kya introductory music late enter karne se mother ki first line clear hui? Same voice aur picture ke do matched-level private cuts compare karein. Listener se first line repeat karwaayein. Agar dono clear hain toh emotional preference record karein.
- M3 observation → proposed lesson → named editor approval → future matching M1 brief. Rule mein format, language, scope, supporting examples aur undo option rahe. Poem ka slow opening successful ho to woh tutorial ka default na bane.

## 11. Delivery order

[Implementation progress and restart notes](ADAPTIVE_PROGRESS.md)

Har phase ka result private preview ya inspectable report ke through verify ho. Pehle ek working example complete karein, phir same capability ko aur formats mein expand karein.

| Order | Deliverable | Exit evidence |
| --- | --- | --- |
| 0 · Baseline | Existing generated book, authored Hindi scene aur quiet poem ke fixtures freeze karein. Current Long/Short samples, scorecard, spend aur cache hits record karein. | Same-input rerun aur existing approval/resume behavior documented. |
| 1 · Direction without rewriting | Small plan schema, profile resolver, creator locks, stable anchors aur authored cue editor. Cassette scene ke liye two private mixes. | Original text identical. “रानी” dono cuts mein clear. Sound-only fix par image ya TTS request zero. |
| 2 · Format-aware writing | Generated vs authored routing, book-independent outline, source checks, language handling aur format-specific review. M3 refill ko bhi isi stage mein align karein. | Story, poem, factual explainer aur legacy book inputs ko appropriate structure mile. Authored-only queue mein book suggestions zero. |
| 3 · Variation | Recent history, close-match explanations, alternate opening, series exemptions aur pinned retries. | Deliberate duplicate detected. Approved refrain preserved. Retry par selected variation stable. |
| 4 · Performance and cut | Voice audition, dictionary, visual continuity, full cue editor, separate Short composition aur measured timeline repair. | One-word, one-image aur one-effect edits independently verified. Playback scorecard mein before/after timestamps. |
| 5 · Portal and release | Guided/Manual controls, dependent options, preview comparison, cost summary, title choice aur exact approval. | Web, Actions aur scheduled inputs agree. Stale approval rejected. Partial release safely resumed. |
| 6 · Learning and extension | Format-scoped lessons, creator feedback, new preset wizard aur independent account fixtures. | Ek additional format existing tools se add ho. Same episode ID do test roots mein use karke isolation verify ho. |

**Rollout** — Per-preset opt-in se start karein. New planner ko pehle read-only comparison mein chalaayein. Phir private Trial, full Drive Preview, creator sign-off aur limited production use. Old buffered drafts apne original plan par resume hon. Rollback mein new planning disable karein aur receipts, checkpoints aur already approved assets preserve karein. Planned changes ko existing [enhancement backlog](ENHANCEMENT_BACKLOG.md) ke live acceptance items ke saath track karein.

### Episode budget and headroom

**Long images · implemented** — [Visual pool rules](multi-visual-scenes.md) ke hisaab se Auto mein poore episode ka base budget `scene count × 5` hai. Har scene ko pehle ek base frame milega. Baaki slots demand ke hisaab se share honge. Ek quiet scene ko 1 frame aur doosre ko 11 mil sakte hain. Ek hi frame par baar-baar cut karne se extra generation nahi hoti.

| Scenes | Shared base | 10% ke saath total | 15% ke saath total | 20% ke saath total (default) |
| --- | ---: | ---: | ---: | ---: |
| 10 | 50 | 55 | 57 | 60 |
| 12 | 60 | 66 | 69 | 72 |
| 14 | 70 | 77 | 80 | 84 |

**Channel settings → Long image budget** mein Auto ya Custom base choose karein. Drive ke `state/brand.json` mein `content.max_long_images` ka value `"auto"` ya 1-120 integer hai. `content.image_headroom_percent` ke options 0, 10, 15 aur 20 hain. Extra slots ka formula `floor(base × percent / 100)` hai. Custom base aur reserve mila kar har scene ke base frame ki jagah honi chahiye.

12 scenes ke liye 48 frames maange toh 48 hi generate honge. 65 maange toh reserve se 5 use honge. 73 maange toh 72 tak allocate honge aur bache hue shot ke liye available speaker ya base artwork reuse hoga. Thumbnail, portraits aur vertical art separately count hote hain. Trial ki free-provider limits apply rahengi.

**Baaki resources · proposed** — Writing revisions, narration retakes, SFX aur render time ka estimate alag units mein rakhein. Jahan creator allow kare, us resource ke liye 10-20% optional reserve rakhein. Ek line ki pronunciation fix karne par sirf affected voice unit ka retake count ho. Quiet scene mein unused SFX allowance ko fill na karein. Existing SFX caps unchanged hain.

- Run se pehle base, available reserve, estimated fresh requests aur cache hits dikhayein. Cost estimate mein paid requests separately dikhein.
- M1, M2 aur retries same episode ke used allowance ko carry forward karein. Retry par reserve dobara add na ho. Creator ki paid spend limit, provider quota aur Trial policy ko headroom increase nahi karega.
- Reserve khatam hone par saved valid take, suitable fallback ya defer option dein. Final receipt mein actual usage, extra use ka reason aur skipped work dikhayein.

### Implementation effort

**Planning estimate** — Existing visual pools, BGM controls, renderers aur preview approval reuse karke 7 phases ko 14 independently testable steps mein baantein. Har range mein development aur local verification included hai. Yeh estimate current repository ke liye hai. Pehle do steps ke actual time se baaki estimate update karein.

| Phase | Steps | Kaam | Active hours |
| --- | --- | --- | ---: |
| 0 | 1 | Book, authored Hindi scene aur poem ke baseline fixtures, replay aur receipts | 3-4 |
| 1 | 2-3 | Versioned production plan aur locks, phir cue editor aur cassette A/B test | 7-11 |
| 2 | 4-5 | Format routing aur writing, phir review rules aur M3 refill | 8-14 |
| 3 | 6-7 | History comparison, phir alternate selection aur stable retries | 5-9 |
| 4 | 8-10 | Voice retakes, visual continuity, phir sound edit aur timeline repair | 12-20 |
| 5 | 11-12 | Portal comparison aur usage report, phir Actions parity aur release recovery | 9-15 |
| 6 | 13-14 | Scoped lessons, phir preset wizard aur isolation tests | 6-11 |
| **Total** | **14** | **Implementation + local checks** | **50-84** |

**5-hour session plan** — Har session mein lagbhag 4 hours focused work aur 1 hour review, unexpected fixes aur handoff ke liye rakhein. Is hisaab se 13-21 sessions plan karein. Ek bada step multiple sessions le sakta hai. Agar 5 hours account ki usage window hai, available work model aur task usage par depend karega.

**First session** — 30 min existing fixtures aur locks inspect karein, 2 hours baseline samples prepare karein, 1 hour unchanged rerun aur approval checks karein, 30 min results record karein. Remaining hour failure recovery ya next step ki schema draft ke liye rakhein. Step 3 tak target ek editable authored Hindi scene aur do comparable private mixes hain.

Har session ke end par completed step, changed files, test result aur next pending check record karein. Live provider access, phone/headphone listening, actual publishing aur analytics observation windows ka elapsed time estimate se alag hai. Shared multi-account deployment [separate plan](CHANNEL_WORKFLOW_PLAN.md) mein hai.

## 12. Acceptance tests

### Engineering regression checklist

- [ ] Existing CLI flags, legacy queue, saved writing checkpoints, voice caches aur old preview approval still work.
- [ ] Channel default change, episode override, locked field, reset aur simultaneous editor saves predictable results dein.
- [ ] Same brief ko story, poem aur explainer mein run karne par structure, review aur timing meaningfully different hon. Non-book output mein accidental book bridge ya brand-specific CTA zero.
- [ ] Locked poem ka text, order, line breaks aur intentional refrain preserve ho. Hindi names aur English terms captions mein correctly render hon.
- [ ] Recent repeated angle aur same opening with renamed characters flag hon. Same episode retry aur intentional series callback false duplicate na banein.
- [ ] M1 image refresh ke baad M2 unchanged base reuse kare. Additional shot ka distinct purpose aur asset ID record ho.
- [ ] Shared image budget ke 48, 65 aur 73 request cases ko 12 scenes par verify karein. Mixed-resource receipt mein retry par reserve double count na ho aur paid ceiling intact rahe.
- [ ] Regular aur cinematic SFX paths separately test hon. 8, 12 aur 13-minute fixtures mein cap, missing anchor, overlapping cue, silent scene aur all-skipped warning verify ho.
- [ ] Custom MP3, horror preset, reset, locked music, missing track aur speech ducking Long/Short mein verify hon. Trial selection production choice mutate na kare.
- [ ] Final files decode hon, frame times ordered hon, captions in bounds hon, opening/ending seek aur duration checks pass hon.
- [ ] Preview par zero uploads. Wrong account, stale title code aur changed media reject hon. Exact approval par zero regeneration. Existing Long ID se Short aur captions retry hon.
- [ ] Trial, buffer, archive aur two-channel fixtures mein private data, history, caches aur release credentials isolated rahein.
- [ ] Provider failure, interrupted save aur missing analytics par next action clear ho. Unchanged retry duplicate spend ya duplicate upload na kare.

### Creative acceptance checklist

- [ ] **First listen** — Naye listener ko background knowledge ke bina central idea, feeling ya step samajh aaya.
- [ ] **Performance** — Naam, pauses, intent aur speaker changes natural lage. Locked text aur voice match hue.
- [ ] **Sound** — Phone aur headphones par important words audible rahe. Har foreground sound ka reason tha. Quiet moments ko jagah mili.
- [ ] **Picture** — Action aur reaction sahi waqt par aaye. Same pose, cut pattern ya motion ki distracting repetition nahi thi.
- [ ] **YouTube package** — Mobile thumbnail readable tha. Title ka promise deliver hua. Short independently clear tha.
- [ ] **Comparison** — Baseline aur revised cut ka strongest difference timestamp ke saath record hua. Jo older take better tha, woh restore kiya ja saka.

### Pilot review record

| Field | Fill after playback |
| --- | --- |
| Episode, format and plan revision | |
| Baseline / revised preview and selected title | |
| Intended viewer experience | |
| Long / Short timestamp and observed issue | |
| One change tested and creator locks preserved | |
| Phone / headphones / muted playback finding | |
| New requests, reused assets and actual spend | |
| Keep / adjust / block, reviewer and reason | |
| Lesson for this episode, series or format | |

**Pehle milestone ka result** — Creator apne exact words ke saath ek scene direct kar paaye, do mixes sun kar weak cue fix kare aur reviewed preview mein wahi change sun sake. Is evidence ke baad broader automation ka decision lein.
