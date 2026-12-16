import { presets, record } from "@/lib/channel-profile";

export type AuthoredScene = { chapter: string; narration: string; visual_prompt: string };
export type AuthoredDraft = { preset: string; title: string; author: string; category: string;
  rights_reference: string; editorial_notes: string; scenes: AuthoredScene[] };

export function authoredQueueEntry(input: unknown, id: string, madeForKids: boolean) {
  const draft = record(input);
  const { preset, scenes } = draft;
  if (typeof preset !== "string" || preset === "book_narration" || !Object.hasOwn(presets, preset) ||
      !Array.isArray(scenes) || scenes.length < 2 || scenes.length > 24) return null;
  if (preset === "kids_story" && !madeForKids) return null;
  function field(value: unknown, length: number) {
    return typeof value === "string" && value.trim().length <= length ? value.trim() : "";
  }
  const title = field(draft.title, 160);
  const author = field(draft.author, 120);
  const category = field(draft.category, 60);
  const rights = field(draft.rights_reference, 1000);
  if (!title || !author || !category || !rights) return null;
  const checkedScenes = scenes.map((row: unknown) => {
    const scene = record(row);
    return { chapter: field(scene.chapter, 50), narration: field(scene.narration, 4000), visual_prompt: field(scene.visual_prompt, 600) };
  });
  if (checkedScenes.some((row) => !row.chapter || !/[\p{L}\p{N}]/u.test(row.narration) || !row.visual_prompt)) return null;
  return { id, title, author, category, status: "pending", parts_total: 1, parts_done: 0,
    editorial_notes: field(draft.editorial_notes, 2000),
    content_submission: { preset, rights_reference: rights, scenes: checkedScenes } };
}
