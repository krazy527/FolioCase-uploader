import { presets, record } from "@/lib/channel-profile";
import { validDirections, type Direction } from "@/lib/production-plan";
import { authoredStory, storyConcept, storyProfile, visualPoolProblem, type StoryConcept, type StoryProfile } from "@/lib/story-profile";

export type AuthoredScene = { chapter: string; narration: string; visual_prompt: string;
  continuity?: string; continue_frame?: boolean };
export type AuthoredDraft = { preset: string; title: string; author: string; category: string;
  input_kind?: "authored" | "brief"; brief?: string; reference?: string; excerpt?: string;
  refrain?: string; opening_choice?: string; thumbnail_text?: string;
  /** Fiction ends on a silent title card unless this is false. */
  ending_card?: boolean;
  /** Auto-split: 2 or 3 planned parts; the server turns the brief into one series entry per part. */
  parts?: number; part_plan?: import("@/lib/part-plan-types").PartPlan;
  creative_preset_id?: string; creative_preset_version?: number;
  standalone_short?: boolean;
  story_profile?: StoryProfile; selected_concept?: StoryConcept; story_bible?: Record<string, unknown>;
  series_id?: string; episode_number?: number;
  rights_reference: string; editorial_notes: string; scenes: AuthoredScene[]; directions?: Direction[] };

export function authoredQueueEntry(input: unknown, id: string, madeForKids: boolean, language = "hi") {
  const draft = record(input);
  const { preset, scenes } = draft;
  if (typeof preset !== "string" || preset === "book_narration" || !Object.hasOwn(presets, preset)) return null;
  if (preset === "kids_story" && !madeForKids) return null;
  function field(value: unknown, length: number) {
    return typeof value === "string" && value.trim().length <= length ? value.trim() : "";
  }
  const title = field(draft.title, 160);
  const author = field(draft.author, 120);
  const category = field(draft.category, 60);
  const rights = field(draft.rights_reference, 1000);
  if (!title || !author || !category || !rights) return null;
  const reference = field(draft.reference, 300);
  const excerpt = field(draft.excerpt, 1000);
  const refrain = field(draft.refrain, 300);
  if (draft.refrain && !refrain) return null;
  // A short line for the thumbnail, in the episode's language. The title and tagline stay off the image.
  const thumbnail = field(draft.thumbnail_text, 34).split(/\s+/).filter(Boolean).join(" ");
  if ((draft.thumbnail_text && !thumbnail) || thumbnail.split(/\s+/).length > 6) return null;
  const thumbnailField = thumbnail ? { thumbnail_text: thumbnail } : {};
  if (draft.ending_card !== undefined && typeof draft.ending_card !== "boolean") return null;
  const endingField = draft.ending_card === false ? { ending_card: false } : {};
  if (preset === "explainer" && (!reference || !excerpt)) return null;
  // An imported JSON may name its series at the top level or in the Story Bible; both must agree with the profile.
  const hints = record(draft.story_bible);
  if ((["series_id", "episode_number"] as const).some((key) =>
    draft[key] !== undefined && hints[key] !== undefined && draft[key] !== hints[key])) return null;
  const seriesHint = { series_id: draft.series_id ?? hints.series_id, episode_number: draft.episode_number ?? hints.episode_number };
  const profileInput = record(draft.story_profile);
  for (const [key, value] of Object.entries(seriesHint)) {
    if (value === undefined) continue;
    if (draft.story_profile === undefined || (profileInput[key] !== undefined && profileInput[key] !== value)) return null;
  }
  const merged = draft.story_profile === undefined ? undefined : { ...profileInput,
    ...Object.fromEntries(Object.entries(seriesHint).filter(([, value]) => value !== undefined)) };
  const story = merged === undefined ? undefined : storyProfile(merged, preset, madeForKids);
  if (story === null || ((draft.selected_concept !== undefined || draft.story_bible !== undefined) && !story)) return null;
  const storyFields = story ? { story_profile: story } : {};
  const base = { id, title, author, category, status: "pending", parts_total: 1, parts_done: 0,
    editorial_notes: field(draft.editorial_notes, 2000),
    ...(preset === "explainer" ? { editorial_sources: [{ id: "source_1", reference, excerpt }] } : {}) };
  if (draft.input_kind === "brief") {
    const brief = field(draft.brief, 3000);
    if (!brief || scenes !== undefined || draft.directions !== undefined ||
        (draft.standalone_short !== undefined && typeof draft.standalone_short !== "boolean")) return null;
    const choice = draft.opening_choice ?? "auto";
    if (typeof choice !== "string" || !["auto", "primary", "alternate"].includes(choice)) return null;
    const concept = draft.selected_concept === undefined ? undefined : storyConcept(draft.selected_concept);
    if (concept === null || draft.story_bible !== undefined) return null;
    return { ...base, content_submission: { preset, rights_reference: rights, input_kind: "brief", brief, ...storyFields,
      ...(concept ? { selected_concept: concept } : {}),
      opening_choice: choice, ...(draft.standalone_short ? { standalone_short: true } : {}), ...(refrain ? { refrain } : {}),
      ...thumbnailField, ...endingField } };
  }
  if ((draft.input_kind !== undefined && draft.input_kind !== "authored") ||
      !Array.isArray(scenes) || scenes.length < 2 || scenes.length > 24) return null;
  const checkedScenes = scenes.map((row: unknown) => {
    const scene = record(row);
    const continuity = field(scene.continuity, 200);
    return { chapter: field(scene.chapter, 50), narration: field(scene.narration, 4000), visual_prompt: field(scene.visual_prompt, 600),
      ...(continuity ? { continuity, continue_frame: scene.continue_frame === true } : {}) };
  });
  if (checkedScenes.some((row) => !row.chapter || !/[\p{L}\p{N}]/u.test(row.narration) || !row.visual_prompt)) return null;
  if (scenes.some((row, i) => record(row).continuity && !checkedScenes[i].continuity) ||
      new Set(checkedScenes.map((row) => row.continuity).filter(Boolean)).size > 6) return null;
  if (draft.directions !== undefined && !validDirections(draft.directions, checkedScenes)) return null;
  if (visualPoolProblem(draft.story_bible, scenes, language)) return null;
  const authored = draft.story_bible === undefined ? undefined : authoredStory(draft.story_bible, scenes);
  if (authored === null || (authored && checkedScenes.some((row) => row.continuity))) return null;
  const storyScenes = authored ? checkedScenes.map((row, i) => ({ ...row, ...authored.metadata[i] })) : checkedScenes;
  return { ...base,
    content_submission: { preset, rights_reference: rights, scenes: storyScenes, ...storyFields,
      ...(authored ? { story_bible: authored.bible } : {}),
      ...(refrain ? { refrain } : {}), ...thumbnailField, ...endingField,
      ...(draft.directions ? { directions: draft.directions } : {}) } };
}
