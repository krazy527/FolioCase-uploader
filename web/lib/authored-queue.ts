import { presets, record } from "@/lib/channel-profile";
import { validDirections, type Direction } from "@/lib/production-plan";

export type AuthoredScene = { chapter: string; narration: string; visual_prompt: string;
  continuity?: string; continue_frame?: boolean };
export type AuthoredDraft = { preset: string; title: string; author: string; category: string;
  input_kind?: "authored" | "brief"; brief?: string; reference?: string; excerpt?: string;
  refrain?: string; opening_choice?: string;
  creative_preset_id?: string; creative_preset_version?: number;
  standalone_short?: boolean;
  rights_reference: string; editorial_notes: string; scenes: AuthoredScene[]; directions?: Direction[] };

export function authoredQueueEntry(input: unknown, id: string, madeForKids: boolean) {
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
  if (preset === "explainer" && (!reference || !excerpt)) return null;
  const base = { id, title, author, category, status: "pending", parts_total: 1, parts_done: 0,
    editorial_notes: field(draft.editorial_notes, 2000),
    ...(preset === "explainer" ? { editorial_sources: [{ id: "source_1", reference, excerpt }] } : {}) };
  if (draft.input_kind === "brief") {
    const brief = field(draft.brief, 3000);
    if (!brief || scenes !== undefined || draft.directions !== undefined ||
        (draft.standalone_short !== undefined && typeof draft.standalone_short !== "boolean")) return null;
    const choice = draft.opening_choice ?? "auto";
    if (typeof choice !== "string" || !["auto", "primary", "alternate"].includes(choice)) return null;
    return { ...base, content_submission: { preset, rights_reference: rights, input_kind: "brief", brief,
      opening_choice: choice, ...(draft.standalone_short ? { standalone_short: true } : {}), ...(refrain ? { refrain } : {}) } };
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
  return { ...base,
    content_submission: { preset, rights_reference: rights, scenes: checkedScenes,
      ...(refrain ? { refrain } : {}),
      ...(draft.directions ? { directions: draft.directions } : {}) } };
}
