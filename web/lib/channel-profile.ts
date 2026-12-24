import { spokenWords } from "@/lib/production-plan";

export type DictionaryEntry = { language: string; word: string; say: string };

export const presets = {
  book_narration: "Book narration",
  original_story: "Original story",
  poetry: "Poetry",
  explainer: "Factual explainer",
  kids_story: "Children’s story",
  custom: "Custom narration",
} as const;

export const releaseModes = {
  scheduled: "Schedule eligible uploads",
  review: "Approve every new preview",
  private: "Private previews only",
} as const;

export type ChannelProfile = typeof defaults;
type JsonObject = Record<string, unknown>;

export const defaults = {
  channel_name: "FolioCase",
  tagline: "Every Book is an Investigation.",
  tagline_hi: "",
  language: "Hinglish",
  visual_style_suffix: "",
  palette: { background: "#121212", accent: "#EF4444", text: "#FAF5EF" },
  portal: { theme: "graphite", accent: "#C9EF81" },
  voice: { voice_id: "hi-IN-MadhurNeural", rate: "+4%", pitch: "-2Hz" },
  publishing: { long_interval_hours: 48, long_lead_hours: 48, short_delay_hours: 12, slot_timezone: "UTC", slot_local_time: "" },
  content: {
    preset: "book_narration", publication_mode: "scheduled", youtube_language: "hi", youtube_category_id: "27",
    default_tags: [] as string[], expected_youtube_channel_id: "", made_for_kids: false, authored_min_seconds: 15,
    max_long_images: "auto" as "auto" | number, image_headroom_percent: 20,
    pronunciation_dictionary: [] as DictionaryEntry[],
    // Mixed Hindi fiction defaults. Intake copies them into each episode's story profile.
    story_genre: "", story_tone: "grounded_cinematic", story_audience: "general_hindi_adult",
    // Fiction: hold scene art until the editor approves each episode's character portraits.
    cast_approval: false,
    // Add “full episode” with the Long's link to every Short (series Shorts always get it).
    link_short_to_long: false,
    // Auto writes from a brief; Guided asks for a concept and portrait approval; Manual takes only final narration.
    creative_mode: "auto" as CreativeMode,
    // "auto" rotates the thumbnail layout per episode; any key of thumbnailStyles pins one layout.
    thumbnail_style: "auto",
    // Lock every scene's shots once the first Drive Preview exists, so later renders keep them.
    lock_shots_after_preview: false,
    // Fiction keeps the screen on the story: the narrator portrait shows only in book episodes unless this is on.
    narrator_avatar_fiction: false,
    // How pictures are made: stills with a camera move, or 2.5D depth parallax. Pinned per episode at its first preview.
    video_style_books: "2.5d" as VideoStyle,
    video_style_fiction: "image" as VideoStyle,
  },
};

// Mirrors src/foliocase/video/video_style.py STYLES; "video" (AI image-to-video) is listed but not selectable yet.
export const videoStyles = {
  image: "Image · still pictures with a slow camera move",
  "2.5d": "2.5D · depth parallax with gentle atmosphere",
} as const;
export type VideoStyle = keyof typeof videoStyles;
export const futureVideoStyles = { video: "Video · AI image-to-video (coming later)" } as const;
export const isVideoStyle = (value: unknown): value is VideoStyle => typeof value === "string" && Object.hasOwn(videoStyles, value);

// Mirrors src/foliocase/publishing/thumbnail_styles.py STYLE_LABELS; a web test keeps them equal.
export const thumbnailStyles = {
  spotlight: "Spotlight · dark side panel", bottom_band: "Bottom band", stacked: "Stacked words",
  diagonal: "Diagonal colour panel", ring: "Focus ring", ribbon: "Angled ribbon", frame: "Accent frame",
  question: "Big question mark", highlight: "Highlighted word", cinema: "Cinema bars", glow: "Glow title",
  duotone: "Duotone",
} as const;

export const creativeModes = {
  auto: "Auto · M1 writes from a brief and follows the release policy",
  guided: "Guided · pick a concept, approve the story and the portraits",
  manual: "Manual · supply the final narration and sound direction",
} as const;
export type CreativeMode = keyof typeof creativeModes;

/** What the creative mode asks of a new queue entry. Release approval rules are separate and never relaxed. */
export function creativeModeProblem(mode: unknown, draft: { input_kind?: string; story_profile?: unknown; selected_concept?: unknown }) {
  if (mode === "manual" && draft.input_kind === "brief") return "Manual mode takes final narration. Switch to Write final narration, or change the mode in Channel settings.";
  if (mode === "guided" && draft.input_kind === "brief" && draft.story_profile && !draft.selected_concept) {
    return "Guided mode: propose story concepts and pick one before queueing this brief.";
  }
  return "";
}

export function record(value: unknown): JsonObject {
  return value && typeof value === "object" && !Array.isArray(value) ? value as JsonObject : {};
}

const color = /^#[\da-f]{6}$/i;
const languageCode = /^[a-z]{2,3}(?:-[a-z\d]{2,8}){0,3}$/i;
const singleWord = (value: unknown) => typeof value === "string" &&
  /^[\p{L}\p{M}\p{N}]{1,60}$/u.test(value) && /[\p{L}\p{N}]/u.test(value);

function dictionary(input: unknown): DictionaryEntry[] {
  if (!Array.isArray(input) || input.length > 100) throw new InvalidProfile("Use up to 100 channel pronunciations.");
  const seen = new Set<string>();
  for (const row of input) {
    if (!row || Object.keys(row).length !== 3 || typeof row.language !== "string" ||
        !languageCode.test(row.language) || !singleWord(row.word) || !singleWord(row.say)) {
      throw new InvalidProfile("Each pronunciation needs a language, one original word and one spoken word.");
    }
    const key = row.language.toLowerCase() + "/" + spokenWords(row.word)[0].anchor;
    if (seen.has(key)) throw new InvalidProfile("This word already has a pronunciation. Edit it in Channel settings.");
    seen.add(key);
  }
  return input;
}

export function addPronunciation(previous: unknown, entry: unknown) {
  const saved = record(previous);
  const content = record(saved.content);
  const rows = dictionary(content.pronunciation_dictionary ?? []);
  return { ...saved, content: { ...content, pronunciation_dictionary: dictionary([...rows, entry]) } };
}
const validKey = (values: object, value: unknown) => typeof value === "string" && Object.hasOwn(values, value);
const validZone = (zone: unknown) => {
  if (typeof zone !== "string" || zone.length > 64 || !/^[A-Za-z0-9_+/-]+$/.test(zone)) return false;
  try { new Intl.DateTimeFormat("en", { timeZone: zone }); return true; } catch { return false; }
};

export function viewProfile(raw: unknown): ChannelProfile {
  const profile = structuredClone(defaults);
  const source = record(raw);
  for (const key of ["channel_name", "tagline", "tagline_hi", "language", "visual_style_suffix"] as const) {
    if (typeof source[key] === "string") profile[key] = source[key];
  }
  for (const group of ["palette", "portal", "voice", "publishing", "content"] as const) {
    const stored = record(source[group]);
    const fields = profile[group] as JsonObject;
    for (const [key, fallback] of Object.entries(fields)) {
      if (key === "pronunciation_dictionary") {
        fields[key] = dictionary(stored[key] ?? []);
      } else if (key === "max_long_images" && typeof stored[key] === "number") {
        fields[key] = stored[key];
      } else if (Array.isArray(fallback) && Array.isArray(stored[key])) {
        fields[key] = stored[key].filter((item): item is string => typeof item === "string");
      } else if (!Array.isArray(fallback) && typeof stored[key] === typeof fallback) fields[key] = stored[key];
    }
  }
  if (!color.test(profile.portal.accent)) profile.portal.accent = defaults.portal.accent;
  if (!["graphite", "midnight", "warm"].includes(profile.portal.theme)) profile.portal.theme = defaults.portal.theme;
  return profile;
}

export class InvalidProfile extends Error {}

// Kept in step with lib/story-profile.ts; duplicated here to avoid a circular import.
export const storyDefaultOptions = {
  genres: ["mystery_thriller_suspense"],
  tones: ["grounded_cinematic", "intimate", "darkly_comic", "hopeful", "lyrical", "urgent"],
  audiences: ["general_hindi_adult", "general_hindi_teen_plus", "family_all_ages"],
};
function storyDefaultsValid(content: JsonObject) {
  const { genres, tones, audiences } = storyDefaultOptions;
  const missing = (key: string) => content[key] === undefined;
  return (missing("story_genre") || content.story_genre === "" || genres.includes(String(content.story_genre))) &&
    (missing("story_tone") || tones.includes(String(content.story_tone))) &&
    (missing("story_audience") || audiences.includes(String(content.story_audience)));
}

export function mergeProfile(previous: unknown, input: unknown): JsonObject {
  const saved = record(previous);
  const incoming = record(input);
  const current = viewProfile(previous);
  const result: JsonObject = { ...saved };
  for (const [key, max] of Object.entries({ channel_name: 50, tagline: 240, tagline_hi: 240, language: 40, visual_style_suffix: 2000 })) {
    const value = incoming[key];
    if (typeof value !== "string" || value.trim().length > max || (["channel_name", "language"].includes(key) && !value.trim())) {
      throw new InvalidProfile(`Enter a valid ${key.replaceAll("_", " ")}.`);
    }
    result[key] = value.trim();
  }
  for (const group of ["palette", "portal", "voice", "publishing", "content"] as const) {
    const patch = record(incoming[group]);
    const original = record(saved[group]);
    const allowed = Object.keys(current[group]).filter((key) => key !== "pronunciation_dictionary" || Object.hasOwn(patch, key));
    if (allowed.some((key) => !Object.hasOwn(patch, key))) throw new InvalidProfile(`Complete all ${group} settings.`);
    result[group] = { ...original, ...Object.fromEntries(allowed.map((key) => [key, patch[key]])) };
  }
  const palette = record(result.palette), portal = record(result.portal), voice = record(result.voice);
  const publishing = record(result.publishing), content = record(result.content);
  if (Object.hasOwn(content, "pronunciation_dictionary")) dictionary(content.pronunciation_dictionary);
  if ([palette.background, palette.accent, palette.text, portal.accent].some((value) => typeof value !== "string" || !color.test(value)) ||
      !["graphite", "midnight", "warm"].includes(String(portal.theme))) {
    throw new InvalidProfile("Choose a portal theme and valid six-digit colors.");
  }
  if (typeof voice.voice_id !== "string" || !/^[\w-]{3,80}$/.test(voice.voice_id) ||
      typeof voice.rate !== "string" || !/^[+-](?:[0-8]?\d|90)%$/.test(voice.rate) ||
      typeof voice.pitch !== "string" || !/^[+-](?:[0-4]?\d|50)Hz$/.test(voice.pitch)) {
    throw new InvalidProfile("Enter a voice ID and supported signed rate and pitch values.");
  }
  if (["long_interval_hours", "long_lead_hours", "short_delay_hours"].some((key) => {
    const hours = publishing[key];
    return typeof hours !== "number" || !Number.isFinite(hours) || hours < 1 || hours > 720;
  }) || !validZone(publishing.slot_timezone) || typeof publishing.slot_local_time !== "string" ||
      (publishing.slot_local_time !== "" && !/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(publishing.slot_local_time))) {
    throw new InvalidProfile("Enter a valid time zone, optional local time and intervals between 1 and 720 hours.");
  }
  if (!validKey(presets, content.preset) || !validKey(releaseModes, content.publication_mode) ||
      typeof content.youtube_language !== "string" || !languageCode.test(content.youtube_language) ||
      typeof content.youtube_category_id !== "string" || !/^[1-9]\d?$/.test(content.youtube_category_id) ||
      typeof content.expected_youtube_channel_id !== "string" || (content.expected_youtube_channel_id !== "" &&
        !/^UC[\w-]{22}$/.test(content.expected_youtube_channel_id)) || typeof content.made_for_kids !== "boolean" ||
      typeof content.authored_min_seconds !== "number" || !Number.isInteger(content.authored_min_seconds) ||
      content.authored_min_seconds < 10 || content.authored_min_seconds > 480) {
    throw new InvalidProfile("Check format, release mode, YouTube channel ID, language, category and minimum duration.");
  }
  if (content.max_long_images !== "auto" && (typeof content.max_long_images !== "number" ||
      !Number.isInteger(content.max_long_images) || content.max_long_images < 1 || content.max_long_images > 120)) {
    throw new InvalidProfile("Choose automatic budgeting or a Long image budget from 1 to 120.");
  }
  if (!storyDefaultsValid(content)) {
    throw new InvalidProfile("Choose an enabled default genre, a supported tone and a general audience.");
  }
  if (typeof content.cast_approval !== "boolean") throw new InvalidProfile("Choose whether portraits need approval.");
  if (typeof content.link_short_to_long !== "boolean") throw new InvalidProfile("Choose whether Shorts link to their Long.");
  if (!Object.hasOwn(creativeModes, String(content.creative_mode))) throw new InvalidProfile("Choose Auto, Guided or Manual creative mode.");
  if (typeof content.lock_shots_after_preview !== "boolean") throw new InvalidProfile("Choose whether to lock shots after the first preview.");
  if (typeof content.narrator_avatar_fiction !== "boolean") throw new InvalidProfile("Choose whether fiction shows the narrator portrait.");
  if (!isVideoStyle(content.video_style_books) || !isVideoStyle(content.video_style_fiction)) {
    throw new InvalidProfile("Choose Image or 2.5D for book and fiction episodes.");
  }
  if (content.thumbnail_style !== "auto" && !Object.hasOwn(thumbnailStyles, String(content.thumbnail_style))) {
    throw new InvalidProfile("Choose a thumbnail layout.");
  }
  if (typeof content.image_headroom_percent !== "number" || ![0, 10, 15, 20].includes(content.image_headroom_percent)) {
    throw new InvalidProfile("Choose a valid image headroom percentage.");
  }
  if (content.preset === "kids_story" && !content.made_for_kids) {
    throw new InvalidProfile("Children’s stories require an explicit Made for Kids setting.");
  }
  if (!Array.isArray(content.default_tags) || content.default_tags.length > 15 ||
      content.default_tags.some((tag) => typeof tag !== "string" || tag.trim().length > 60 || /[<>]/.test(tag))) {
    throw new InvalidProfile("Enter up to 15 tags of at most 60 characters each.");
  }
  const tags = [...new Set((content.default_tags as string[]).map((tag) => tag.trim()).filter(Boolean))];
  if (tags.join(",").length > 450) throw new InvalidProfile("Keep default tags below 450 characters total.");
  content.default_tags = tags;
  return result;
}
