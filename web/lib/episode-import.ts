import { authoredQueueEntry } from "@/lib/authored-queue";
import { record } from "@/lib/channel-profile";
import { validDirections } from "@/lib/production-plan";
import { sceneStoryKeys, visualPoolProblem } from "@/lib/story-profile";

function checkAnchors(scene: Record<string, unknown>, prefix: string) {
  const narration = String(scene.narration).trim().replace(/\s+/g, " ");
  const dialogue: { start: number; end: number }[] = [];
  for (const [name, key, limit] of [["dialogue_turns", "text", 3], ["shot_plan", "anchor", 6]] as const) {
    const rows = scene[name] ?? [];
    if (!Array.isArray(rows) || rows.length > limit) throw new Error(`${prefix}${name} needs up to ${limit} entries.`);
    rows.forEach((row, index) => {
      const value = record(row)[key];
      const phrase = typeof value === "string" ? value.trim().replace(/\s+/g, " ") : "";
      const max = key === "text" ? 400 : 120;
      if (phrase.length > max) throw new Error(`${prefix}${name} #${index + 1} · ${key} exceeds ${max} characters.`);
      const escaped = phrase.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      const hits = [...narration.matchAll(new RegExp(`(?<![\\p{L}\\p{N}_])${escaped}(?![\\p{L}\\p{N}_])`, "gu"))];
      if (!phrase || hits.length !== 1) {
        throw new Error(`${prefix}${name} #${index + 1} · ${key} must occur exactly once in narration.`);
      }
      const start = hits[0].index;
      const end = start + phrase.length;
      if (name === "dialogue_turns") {
        if (dialogue.some(turn => start < turn.end && end > turn.start))
          throw new Error(`${prefix}Dialogue lines must not overlap.`);
        dialogue.push({ start, end });
      } else if (scene.visual_pool && dialogue.some(turn => {
        if (end <= turn.start || start >= turn.end) return false;
        // Attached quotes and punctuation stay with the line in the voice track.
        return /[\p{L}\p{N}]/u.test(narration.slice(start, turn.start) + narration.slice(turn.end, end));
      })) {
        throw new Error(`${prefix}Keep shot_plan #${index + 1} inside one speaker turn.`);
      }
    });
  }
}

export function parseEpisode(text: string, kids: boolean, language = "hi") {
  let value: unknown;
  try {
    value = JSON.parse(text.trim().replace(/^```(?:json)?\s*([\s\S]*?)\s*```$/i, "$1"));
  } catch {
    throw new Error("Invalid JSON. Check quotes, commas and closing brackets.");
  }
  const draft = record(value);
  if (JSON.stringify(value).length > 130_000) throw new Error("Episode exceeds 130,000 characters.");
  const scenes = draft.scenes;
  if (draft.input_kind === "brief" || !Array.isArray(scenes) || scenes.length < 2 || scenes.length > 24)
    throw new Error("Provide one complete episode with 2-24 scenes.");
  function check(row: Record<string, unknown>, key: string, max: number, prefix = "") {
    const field = row[key];
    if (typeof field !== "string" || !field.trim() || field.trim().length > max)
      throw new Error(`${prefix}${key} needs 1-${max} characters.`);
  }
  check(draft, "title", 160);
  check(draft, "author", 120);
  check(draft, "category", 60);
  check(draft, "rights_reference", 1000);
  if (draft.editorial_notes) check(draft, "editorial_notes", 2000);
  if (draft.thumbnail_text !== undefined) check(draft, "thumbnail_text", 34);
  if (draft.ending_card !== undefined && typeof draft.ending_card !== "boolean")
    throw new Error("ending_card must be true or false.");
  const directions = draft.directions;
  if (directions !== undefined && (!Array.isArray(directions) || directions.length !== scenes.length))
    throw new Error("Use one directions entry per scene, in the same order.");
  const supported = new Set(["chapter", "narration", "visual_prompt", "continuity", "continue_frame",
    ...(draft.story_bible ? sceneStoryKeys : [])]);
  scenes.forEach((scene, i) => {
    const prefix = `Scene ${i + 1} · `;
    check(record(scene), "chapter", 50, prefix);
    check(record(scene), "narration", 4000, prefix);
    check(record(scene), "visual_prompt", 600, prefix);
    const row = record(scene);
    const unknown = Object.keys(row).find((key) => !supported.has(key));
    if (unknown) {
      if (sceneStoryKeys.some((key) => key === unknown))
        throw new Error(`${prefix}${unknown} requires story_profile and story_bible. See the cinematic example.`);
      throw new Error(`${prefix}${unknown} is not an authored scene field. Check the example before importing.`);
    }
    if (draft.story_bible) {
      if (row.continuity) throw new Error(`${prefix}Use location_id instead of continuity with a Story Bible.`);
      check(row, "location_id", 32, prefix);
      checkAnchors(row, prefix);
    }
    if (Array.isArray(directions) && !validDirections([directions[i]], [{ narration: String(row.narration) }]))
      throw new Error(`${prefix}Check directions, protected words, cue timing and anchor occurrence.`);
  });
  if (draft.preset === "kids_story" && !kids) throw new Error("Enable Made for Kids in Channel settings first.");
  if (draft.story_profile && kids) throw new Error("Genre story profiles are unavailable on Made for Kids channels.");
  if (draft.story_bible && !draft.story_profile) throw new Error("A Story Bible requires a story_profile.");
  const poolProblem = visualPoolProblem(draft.story_bible, scenes, language);
  if (poolProblem) throw new Error(poolProblem);
  const entry = authoredQueueEntry(draft, "preview", kids, language);
  if (!entry) throw new Error("Check preset, scene details and optional fields against the example. Explainers require reference and excerpt.");
  return { draft, title: entry.title, count: scenes.length };
}
