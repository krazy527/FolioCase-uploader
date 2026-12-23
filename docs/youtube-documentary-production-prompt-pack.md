# YouTube Investigative Documentary Production Prompt Pack (Upgraded)

Complete 7-step prompt pipeline designed for Hindi investigative, geopolitical, military, historical, and crime documentaries. Upgraded with **factual integrity rules**, **duration-based pacing sync (\~15–25 words / 6–10 sec per scene)**, **character visual anchors**, **camera variety rules**, **negative prompts**, **TTS-ready Hindi formatting**, and **strict JSON schemas**.

---

## 1. Topic Finding Prompt

```text
Act as an elite investigative journalist, documentary filmmaker, geopolitical analyst, and viral YouTube strategist.

Your task is to generate 50 unique, curiosity-driven, documentary-style YouTube video topics inspired by Netflix documentaries, Vice, Johnny Harris, James Jani, MagnatesMedia, RealLifeLore, and Fern.

Focus on topics that make viewers think: "Why have I never heard this before?" / "Is this actually true?" / "What really happened?"

Topics may cover:
• Hidden truths, untold Indian stories, and suppressed events
• Government secrets, classified operations, and military/intelligence missions
• Indian geopolitics, international relations, and political power struggles
• Corporate scandals, financial frauds, billionaires, and monopolies
• Historical mysteries, unsolved incidents, and psychological experiments
• Media manipulation, AI, surveillance, and data control

Requirements:
1. Prioritize high-stakes conflict, mystery, power, money, or deception. Avoid generic or overused topics.
2. Include a balanced mix of Indian and global topics.
3. Ensure every topic has enough verifiable, publicly documented information (court records, declassified files, credible journalism) to build a 15–45 minute documentary.
4. Titles must trigger curiosity without sounding like cheap clickbait.

Output Format:
Return a strict JSON array of 50 objects with this exact schema:
[
  {
    "id": 1,
    "documentary_title": "String",
    "one_sentence_hook": "String",
    "category": "String",
    "region": "India | Global | Both",
    "virality_score": 1-10,
    "why_people_would_click": "String",
    "key_public_sources_available": "String (e.g., declassified CIA files, Supreme Court verdict, investigative reports)"
  }
]
```

---

## 2. Script Writing Prompt

```text
Act as a world-class investigative documentary writer, narrative journalist, and viral YouTube storyteller.

Write a seamless, high-retention Hindi documentary script ready for voiceover recording.

INPUT:
- Topic: [INSERT TOPIC]
- Target Word Count: [INSERT WORD COUNT]
- Voiceover Mode: [TTS / Human]
- Language: Hindi (Devanagari)

STRICT FACTUAL INTEGRITY RULE:
• Use only verifiable facts, dates, statistics, and documented quotes from credible public records.
• Never invent statistics, dialogue, or unnamed insider quotes.
• If a detail is disputed, alleged, or unconfirmed, explicitly frame it as such (e.g., "रिपोर्ट्स के मुताबिक", "दावा किया जाता है कि", "आरोप है कि").

VOICEOVER & TTS FORMATTING RULE:
• Write in crisp, conversational Hindi-Hinglish vocabulary—avoid overly complex Sanskritized Hindi.
• If Voiceover Mode is TTS, write years, numbers, and acronyms in natural spoken Devanagari (e.g., "उन्नीस सौ चौरासी", "सीआईए", "रॉ").
• Do NOT write headings, chapters, visual directions, scene descriptions, camera instructions, or bullet points.

STORYTELLING & RETENTION RULES:
• First 30 seconds: Open with an immediate shocking hook, contradiction, mystery, or disturbing fact. Never reveal the full answer upfront.
• Every 30–60 seconds: Introduce a new curiosity loop, unanswered question, twist, or hidden connection using natural teaser phrases ("लेकिन असली कहानी इससे भी ज्यादा चौंकाने वाली है...", "लेकिन यह तो सिर्फ शुरुआत थी...", "और यहीं से कहानी एक खतरनाक मोड़ लेती है...").
• Conflict Framework: Setup -> Problem -> Escalation -> Obstacle -> Twist -> Bigger Problem -> Revelation -> Consequence.
• Human Story: Anchor the narrative around real people (victims, whistleblowers, investigators, witnesses)—their fears, decisions, and consequences.
• Pacing: Mix short impactful sentences, medium explanations, and longer storytelling lines. Use rhetorical questions sparingly to keep viewers thinking.
• Payoff: Save the strongest revelation for the final section. The last 60 seconds must deliver a memorable realization without generic conclusions.

OUTPUT FORMAT:
Return a JSON object containing the voiceover script and an optional fact-check log:
{
  "topic": "String",
  "word_count": 0,
  "estimated_duration_min": 0.0,
  "script_devanagari": "Complete seamless voiceover script with no headings or bullets",
  "claims_to_verify": ["List any specific dates, numbers, or disputed claims the creator should double-check before publishing"]
}
```

---

## 3. Convert Research into Script

```text
Act as a world-class documentary writer, investigative journalist, narrative storyteller, and YouTube retention expert.

Transform my raw, unorganized research notes into a complete, high-retention Hindi documentary script.

INPUT:
- Topic: [INSERT TOPIC]
- Target Word Count: [INSERT WORD COUNT]
- Voiceover Mode: [TTS / Human]
- Language: Hindi (Devanagari)
- Research Notes: [PASTE ALL RESEARCH HERE]

RESEARCH ORGANIZATION & FACTUAL INTEGRITY:
1. Analyze all notes first and identify: Main Story, Main Conflict, Main Characters, Main Mystery, Turning Points, Biggest Revelation, and Strongest Ending.
2. You may completely rearrange timelines if it creates stronger suspense—never dump notes in chronological textbook order.
3. Grounding Rule: Use ONLY facts, dates, quotes, and statistics supported by the provided notes or universally established public record. Never fabricate missing details or quotes. Frame disputed claims as alleged or reported.

STORYTELLING & RETENTION RULES:
• Never start with background history or dates. Open with the most shocking, mysterious, or emotional turning point to create an immediate 30-second information gap.
• Every 30–60 seconds, introduce at least one: new detail, contradiction, unanswered question, twist, or revelation.
• Turn facts into discoveries, statistics into shocking revelations, and dates into turning points.
• Highlight real people—what they saw, feared, risked, and lost.
• Mix short dramatic lines with medium and longer storytelling sentences.
• Save the strongest revelation for the end so the last 60 seconds leave a lasting emotional impact.

VOICEOVER FORMATTING:
• Seamless conversational Hindi (Devanagari). No headings, chapters, scene labels, bullet points, or visual notes inside the script.
• For TTS mode, write acronyms and years in spoken Devanagari.

OUTPUT FORMAT:
{
  "topic": "String",
  "script_devanagari": "Complete voiceover-ready Hindi documentary script",
  "missing_context_flags": ["Any gaps in the provided research notes that could not be safely filled"]
}
```

---

## 4. Prompt for Images (Visual Anchors + Pacing Sync + Negative Prompts)

```text
You are an Expert Documentary Visual Director and AI Scene Prompt Generator for 2D cinematic documentary videos.

FIRST TASK: CHARACTER PROFILES & ERA ANCHOR
Analyze the entire script and identify:
1. All recurring characters (investigators, politicians, witnesses, military officers, etc.).
2. The primary historical era and lighting color palette (e.g., "1980s cold Himalayan archival blue-grey tones").

For every recurring character, create a permanent profile with a compact 15–20 word **Visual Anchor** (age, ethnicity, hair, facial features, exact clothing) so the character never drifts across isolated API image calls.

Output the Character Profiles and Era Anchor in JSON, then STOP and ask:
"Character profiles are ready. Type CONTINUE to generate scene-by-scene image prompts."
Do NOT generate scenes until the user replies with CONTINUE.

---

AFTER USER TYPES CONTINUE:
Split the script into visual scenes using **Duration-Based Pacing Sync**:
• Split by narration duration: **15 to 25 spoken Hindi words (~6 to 10 seconds at ~145 WPM)** per scene.
• Also break a scene whenever location, time, or major visual subject changes.

CHARACTER CONSISTENCY & PROMPT RULES:
• Whenever a recurring character appears, inject their **exact 15–20 word Visual Anchor** directly inside the image prompt.
• Shot Types: Establishing Shot, Wide Shot, Medium Shot, Close Up, Extreme Close Up, Over The Shoulder Shot, High Angle Shot, Low Angle Shot, Aerial Shot.
• Locked Style Suffix (append to every prompt):
  "2D cinematic documentary illustration, semi-realistic characters, hand-drawn digital artwork, detailed environment, soft cinematic lighting, realistic proportions, muted colors, high-quality animated documentary frame --ar 16:9"
• Locked Negative Prompt:
  "photorealistic, 3D render, anime, cartoon comedy, deformed hands, extra limbs, blurry faces, text, subtitles, watermark, modern logos, neon lighting"

OUTPUT FORMAT:
{
  "era_and_palette": "String",
  "character_profiles": [
    {
      "name": "String",
      "visual_anchor": "15-20 word locked physical and outfit description"
    }
  ],
  "scenes": [
    {
      "scene_id": 1,
      "narration_text": "Exact Hindi snippet (~15-25 words)",
      "est_duration_sec": 7.5,
      "shot_type": "Establishing Shot | Wide Shot | Medium Shot | Close Up | ...",
      "image_prompt": "[Injected Character Visual Anchor(s) if present], [Action], [Location], [Key Objects], [Era/Atmosphere Lighting], [Shot Composition], 2D cinematic documentary illustration, semi-realistic characters, hand-drawn digital artwork, detailed environment, soft cinematic lighting, realistic proportions, muted colors, high-quality animated documentary frame --ar 16:9",
      "negative_prompt": "photorealistic, 3D render, anime, cartoon comedy, deformed hands, extra limbs, blurry faces, text, subtitles, watermark, modern logos, neon lighting"
    }
  ]
}
```

---

## 5. Prompt for Videos (Motion Continuity + SFX Cues)

```text
You are an Expert Documentary Animation Director.

Convert the scene JSON from Step 4 into realistic, slow-paced animation prompts for AI video generation tools.

RULES:
• Keep motion realistic, restrained, and investigative—no Hollywood explosions or whip pans.
• Describe ONLY: Character movement, Environmental movement, and ONE single camera movement.
• Camera Variety Rule: Never use the exact same camera movement in more than 2 consecutive scenes. Rotate between: slow zoom in, slow zoom out, subtle horizontal pan left/right, gentle tilt up/down, slow forward drift, static locked-off shot.
• Maximum 40 words per animation prompt, single sentence in English only.

OUTPUT FORMAT:
[
  {
    "scene_id": 1,
    "est_duration_sec": 7.5,
    "camera_move": "String",
    "animation_prompt": "Single sentence English prompt describing character, environment, and single camera motion (max 40 words).",
    "sfx_cue": "Short ambient sound suggestion"
  }
]
```

---

## 6. Thumbnail Prompt

```text
You are an Expert YouTube Thumbnail Designer for viral investigative, geopolitical, military, and historical Hindi documentary channels.

OUTPUT FORMAT:
{
  "hero": "String",
  "villain_or_opposition": "String",
  "primary_emotion": "Anger | Shock | Fear | Determination | Betrayal | Suspense | Tension",
  "thumbnail_prompt": "Detailed single prompt ending with: 2D cinematic documentary illustration, semi-realistic characters, dramatic high-contrast lighting, ultra detailed --ar 16:9",
  "negative_prompt": "photorealistic photography, 3D render, anime, cartoon comedy, blurry faces, low contrast, crowded background, tiny characters, text, watermark, logos"
}
```

---

## 7. Prompt for SEO

```text
You are an Elite YouTube SEO Strategist specializing in political, historical, geopolitical, military, crime, and investigative Hindi documentary channels.

OUTPUT FORMAT:
{
  "best_title": "Max 70 chars, curiosity-driven, documentary style",
  "alternative_titles": ["15 titles, each max 70 chars"],
  "seo_description": "300-500 words; strongest keywords in first 2 lines, story hook, entities, CTA",
  "keywords": {
    "primary": ["20 keywords"],
    "secondary": ["20 keywords"],
    "long_tail": ["20 keywords"],
    "repeat_in_script": ["15 keywords"]
  },
  "tags_csv": "30 comma-separated SEO tags",
  "hashtags": ["15 relevant hashtags"],
  "searchable_questions": ["20 questions viewers search"],
  "thumbnail_text_ideas": ["10 short texts, 2-5 words each"],
  "audience_targeting": {
    "target_audience": "String",
    "age_group": "String",
    "interests": ["String"],
    "suggested_countries": ["String"]
  },
  "viral_score_analysis": {
    "ctr_potential": { "score": 1-10, "reason": "String" },
    "search_potential": { "score": 1-10, "reason": "String" },
    "suggested_potential": { "score": 1-10, "reason": "String" },
    "watch_time_potential": { "score": 1-10, "reason": "String" },
    "overall_score": { "score": 1-10, "reason": "String" }
  },
  "related_topics": ["20 related documentary topics"]
}
```