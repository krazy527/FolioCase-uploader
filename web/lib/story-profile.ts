import { record } from "@/lib/channel-profile";

// Mirrors src/foliocase/channel/story_catalog.json. The web regression suite checks that both stay equal.
export const storyCatalog = {
  channel_identity: "mixed_hindi_fiction",
  genres: {
    mystery_thriller_suspense: { label: "Mystery / Thriller / Suspense", enabled: true,
      subgenres: ["detective_mystery", "psychological_thriller", "supernatural_mystery", "crime_thriller",
        "domestic_suspense", "survival_suspense"] },
    horror_supernatural: { label: "Horror / Supernatural", enabled: false,
      subgenres: ["ghost_story", "folk_horror", "psychological_horror"] },
    emotional_drama: { label: "Emotional / Family / Relationship drama", enabled: false,
      subgenres: ["family_drama", "relationship_drama", "coming_of_age"] },
    scifi_fantasy_adventure: { label: "Sci-fi / Fantasy / Adventure", enabled: false,
      subgenres: ["near_future", "mythic_fantasy", "quest_adventure"] },
    comedy_slice_of_life: { label: "Comedy / Slice of life / Romance / Historical", enabled: false,
      subgenres: ["comedy", "slice_of_life", "romance", "historical_fiction"] },
  } as Record<string, { label: string; enabled: boolean; subgenres: string[] }>,
  tones: ["grounded_cinematic", "intimate", "darkly_comic", "hopeful", "lyrical", "urgent"],
  moods: ["suspenseful", "eerie", "tense", "melancholic", "warm", "hopeful", "reflective", "relieved"],
  audience_profiles: ["general_hindi_adult", "general_hindi_teen_plus", "family_all_ages"],
  visual_styles: ["cinematic_illustrated"],
  ending_types: ["resolved", "bittersweet", "ambiguous", "fair_twist", "series_cliffhanger"],
  intensities: ["low", "moderate", "high"],
  duration_modes: ["story_decides", "target"],
  age_bands: ["child", "teen", "young_adult", "adult", "middle_aged", "older_adult"],
  character_roles: ["protagonist", "antagonist", "ally", "suspect", "witness", "mentor", "supporting"],
};

export const storyTextLimits = { setting: 200, period: 80, region: 80, main_character: 300, must_include: 600,
  avoid: 600, content_boundaries: 400, premise: 600 } as const;
export type StoryText = keyof typeof storyTextLimits;
export type StoryProfile = {
  schema_version: 1; genre: string; subgenre?: string; tone: string; mood: string; audience_profile: string;
  visual_style: string; intensity: string; ending_type?: string; series_id?: string; recurring_character_ids?: string[];
  episode_number?: number; series_title?: string;
  delivery: { long: true; short: true; duration_mode: string; target_minutes?: number };
  originality_declared: boolean;
} & Partial<Record<StoryText, string>>;

export const label = (value: string) => value.replaceAll("_", " ").replace(/^./, (first) => first.toUpperCase());
export const enabledGenres = () => Object.entries(storyCatalog.genres).filter(([, genre]) => genre.enabled);
const id = /^[a-z][a-z0-9_]{0,31}$/;

export function defaultStoryProfile(content: Record<string, unknown> = {}): StoryProfile {
  const pick = (value: unknown, options: string[], fallback: string) =>
    typeof value === "string" && options.includes(value) ? value : fallback;
  const genre = pick(content.story_genre, enabledGenres().map(([key]) => key), enabledGenres()[0][0]);
  return { schema_version: 1, genre, tone: pick(content.story_tone, storyCatalog.tones, "grounded_cinematic"),
    mood: "suspenseful", audience_profile: pick(content.story_audience, storyCatalog.audience_profiles, "general_hindi_adult"),
    visual_style: "cinematic_illustrated", intensity: "moderate",
    delivery: { long: true, short: true, duration_mode: "story_decides" }, originality_declared: false };
}

/** Same rules as Python validate_story_profile. Returns null when the profile cannot be queued. */
export function storyProfile(input: unknown, preset: string, madeForKids: boolean): StoryProfile | null {
  const raw = record(input);
  const genre = storyCatalog.genres[String(raw.genre)];
  const one = (value: unknown, options: string[]) => typeof value === "string" && options.includes(value);
  const optional = (value: unknown, options: string[]) => value === undefined || value === "" || one(value, options);
  const delivery = record(raw.delivery);
  if (raw.schema_version !== 1 || preset !== "original_story" || madeForKids || !genre?.enabled ||
      !optional(raw.subgenre, genre.subgenres) || !one(raw.tone, storyCatalog.tones) || !one(raw.mood, storyCatalog.moods) ||
      !one(raw.audience_profile, storyCatalog.audience_profiles) || !one(raw.visual_style, storyCatalog.visual_styles) ||
      !one(raw.intensity, storyCatalog.intensities) || !optional(raw.ending_type, storyCatalog.ending_types) ||
      (raw.publishing_mode !== undefined && raw.publishing_mode !== "creator_approval") ||
      (raw.audience_profile === "family_all_ages" && raw.intensity === "high") ||
      delivery.long !== true || delivery.short !== true || !one(delivery.duration_mode, storyCatalog.duration_modes) ||
      (delivery.duration_mode === "target" && (!Number.isInteger(delivery.target_minutes) ||
        Number(delivery.target_minutes) < 2 || Number(delivery.target_minutes) > 20)) ||
      raw.originality_declared !== true) return null;
  const series = raw.series_id ?? "";
  const recurring = raw.recurring_character_ids ?? [];
  if (typeof series !== "string" || (series && !id.test(series)) || !Array.isArray(recurring) || recurring.length > 5 ||
      recurring.some((item) => typeof item !== "string" || !id.test(item)) || new Set(recurring).size !== recurring.length ||
      ((recurring.length || raw.ending_type === "series_cliffhanger") && !series)) return null;
  // Same rules as Python: an episode number and a series title belong to a series ID.
  const number = raw.episode_number;
  const seriesTitle = raw.series_title ?? "";
  if ((number !== undefined && (!Number.isInteger(number) || Number(number) < 1 || Number(number) > 999)) ||
      typeof seriesTitle !== "string" || seriesTitle.length > 100 ||
      ((number !== undefined || seriesTitle.trim()) && !series)) return null;
  const profile: StoryProfile = { schema_version: 1, genre: String(raw.genre), tone: String(raw.tone), mood: String(raw.mood),
    audience_profile: String(raw.audience_profile), visual_style: String(raw.visual_style), intensity: String(raw.intensity),
    delivery: { long: true, short: true, duration_mode: String(delivery.duration_mode),
      ...(delivery.duration_mode === "target" ? { target_minutes: Number(delivery.target_minutes) } : {}) },
    originality_declared: true,
    ...(raw.subgenre ? { subgenre: String(raw.subgenre) } : {}),
    ...(raw.ending_type ? { ending_type: String(raw.ending_type) } : {}),
    ...(series ? { series_id: series } : {}), ...(recurring.length ? { recurring_character_ids: recurring as string[] } : {}),
    ...(number !== undefined ? { episode_number: Number(number) } : {}),
    ...(seriesTitle.trim() ? { series_title: seriesTitle.trim().replace(/\s+/g, " ") } : {}) };
  for (const [key, limit] of Object.entries(storyTextLimits)) {
    const value = raw[key] ?? "";
    if (typeof value !== "string" || value.length > limit) return null;
    if (value.trim()) profile[key as StoryText] = value.trim().replace(/\s+/g, " ");
  }
  return profile;
}

const conceptLimits = { title: 100, premise: 400, protagonist_goal: 300, conflict: 300, distinctness: 300,
  emotional_direction: 200, opening_question: 200, payoff: 300, risks: 300 } as const;
export type StoryConcept = Partial<Record<keyof typeof conceptLimits, string>>;

/** A concept chosen at intake. Saved in the queue entry so writing retries keep its direction. */
export function storyConcept(input: unknown): StoryConcept | null {
  const raw = record(input);
  if (Object.keys(raw).some((key) => !Object.hasOwn(conceptLimits, key))) return null;
  const concept: StoryConcept = {};
  for (const [key, limit] of Object.entries(conceptLimits)) {
    const value = raw[key] ?? "";
    if (typeof value !== "string" || value.length > limit) return null;
    if (value.trim()) concept[key as keyof StoryConcept] = value.trim().replace(/\s+/g, " ");
  }
  return concept.premise ? concept : null;
}

export const sceneStoryKeys = ["location_id", "time_id", "character_ids", "prop_ids", "character_states", "dialogue_turns",
  "shot_plan", "visual_pool", "setup_ids", "payoff_ids", "mood", "continue_frame"] as const;

/** Authored pools supply prompts only. M1 assigns filenames and derives beat IDs from dialogue. */
export function visualPoolProblem(bible: unknown, scenes: unknown[], language: string) {
  const cast = record(bible).characters;
  const speakers = new Set(Array.isArray(cast) ? cast.filter(c => record(record(c).voice).voice_role).map(c => record(c).id) : []);
  const seen = new Set<string>();
  for (const [index, raw] of scenes.entries()) {
    const scene = record(raw);
    const pool = scene.visual_pool;
    const shots = Array.isArray(scene.shot_plan) ? scene.shot_plan : [];
    const prefix = `Scene ${index + 1} · `;
    if (pool === undefined && !shots.some(shot => record(shot).visual_id !== undefined)) continue;
    if (!Array.isArray(pool) || !pool.length) return prefix + "Provide a nonempty visual_pool for visual_id references.";
    if (!speakers.size || !/^hi(-|$)/i.test(language))
      return prefix + "Visual pools need a Hindi channel and a Story Bible character with a voice.";
    const local = new Set<string>();
    const present = new Set(Array.isArray(scene.character_ids) ? scene.character_ids : []);
    for (const item of pool) {
      const { visual_id: key, role, framing, character_ids: ids = [], visual_prompt: prompt, speaker, image_file } = record(item);
      if (typeof key !== "string" || !/^[a-zA-Z][a-zA-Z0-9_-]{0,63}$/.test(key) || seen.has(key))
        return prefix + "Each visual_id must be unique across the episode and start with a letter.";
      seen.add(key);
      local.add(key);
      if (typeof role !== "string" || !["establishing", "speaker", "action_insert", "reaction"].includes(role) ||
          typeof framing !== "string" || !["wide", "interaction", "close_up", "detail"].includes(framing) ||
          typeof prompt !== "string" || !prompt.trim() || prompt.length > 420 || (image_file !== undefined && image_file !== ""))
        return prefix + `${key} needs a role, framing and visual_prompt (1-420 characters). Omit image filenames.`;
      if (!Array.isArray(ids) || ids.some(id => typeof id !== "string" || !present.has(id)) ||
          ((role === "speaker" || speaker !== undefined) && (!speakers.has(speaker) || !ids.includes(speaker))))
        return prefix + `Check ${key} character_ids. A speaker must be visible and have a voice.`;
    }
    for (const shot of shots) {
      const key = record(shot).visual_id;
      if (typeof key !== "string" || !local.has(key))
        return prefix + "Every shot_plan entry needs a visual_id from this scene's visual_pool.";
    }
  }
  if (seen.size && scenes.some(row => /\s{2,}|[\r\n\t]/u.test(String(record(row).narration).trim())))
    return "For visual pools use single spaces and no line breaks in every scene’s narration.";
}

/** Shape checks for creator-supplied Story Bible data. M1 validates every reference before writing. */
export function authoredStory(bible: unknown, scenes: unknown[]) {
  const value = record(bible);
  const size = JSON.stringify(bible ?? null).length;
  if (!Object.keys(value).length || size > 40_000 || !Array.isArray(value.characters) || !value.characters.length ||
      !Array.isArray(record(value.world).locations)) return null;
  const metadata = scenes.map((row) => Object.fromEntries(sceneStoryKeys
    .filter((key) => record(row)[key] !== undefined).map((key) => [key, record(row)[key]])));
  if (metadata.some((row) => typeof row.location_id !== "string" || !id.test(row.location_id))) return null;
  return { bible: value, metadata };
}

// A ready-made preset starting point. Saving it creates an ordinary versioned preset in this Drive root.
export const mysteryTemplate = {
  base: "original_story", genre: "mystery_thriller_suspense", name: "Mystery / Thriller / Suspense",
  writing: "Open on a concrete anomaly, decision or threat. Plant every clue where the viewer can see or hear it " +
    "before the reveal uses it. Escalate through choices and consequences. Resolve the central question without a moral lecture.",
  review: "Can a first-time viewer state the mystery, follow the clues and accept the reveal?",
};
