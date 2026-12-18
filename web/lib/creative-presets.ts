import { createHash, randomUUID } from "node:crypto";
import { presets, record } from "@/lib/channel-profile";
import { getNamedJson } from "@/lib/drive";
import { storyCatalog } from "@/lib/story-profile";

export const presetFile = "creative_presets.json";
export type CreativePreset = {
  id: string; version: number; base: string; name: string; writing: string; review: string;
  genre?: string; subgenre?: string;
};

export { mysteryTemplate } from "@/lib/story-profile";
export type PresetList = { presets: CreativePreset[]; revision: string };

function fields(input: unknown) {
  const { base, name, writing, review, genre, subgenre } = record(input);
  if (typeof base !== "string" || base === "book_narration" || !Object.hasOwn(presets, base) ||
      typeof name !== "string" || !name.trim() || name.length > 60 ||
      typeof writing !== "string" || !writing.trim() || writing.length > 1200 ||
      typeof review !== "string" || !review.trim() || review.length > 300) return null;
  const story = genre ? storyCatalog.genres[String(genre)] : undefined;
  if (genre && (base !== "original_story" || !story?.enabled)) return null;
  if (subgenre && (!story || !story.subgenres.includes(String(subgenre)))) return null;
  return { base, name: name.trim(), writing: writing.trim(), review: review.trim(),
    ...(genre ? { genre: String(genre) } : {}), ...(subgenre ? { subgenre: String(subgenre) } : {}) };
}

export async function readPresets(state: string) {
  const file = await getNamedJson(state, presetFile);
  const saved = file ? file.data : { schema_version: 1, presets: [] };
  const rows: CreativePreset[] = saved?.presets;
  if (saved?.schema_version !== 1 || !Array.isArray(rows) || rows.some((row) =>
    !fields(row) || !/^preset_[a-f0-9]{32}$/.test(row.id) || !Number.isSafeInteger(row.version) || row.version < 1) ||
    new Set(rows.map((row) => row.id)).size !== rows.length) {
    throw new Error("The saved creative preset library needs review. Check creative_presets.json.");
  }
  const revision = createHash("sha256").update(JSON.stringify(saved)).digest("hex");
  return { fileId: file?.id, presets: rows, revision };
}

export function updatePresets(rows: CreativePreset[], input: unknown) {
  const { id, action } = record(input);
  const existing = rows.find((row) => row.id === id);
  if (action === "remove") return existing ? rows.filter((row) => row.id !== id) : null;
  const next = fields(input);
  if (!next || action !== "save" || (id && !existing) || (existing && next.base !== existing.base) ||
      rows.some((row) => row.id !== id && row.name.toLowerCase() === next.name.toLowerCase())) return null;
  if (!existing) return [...rows, { ...next, id: "preset_" + randomUUID().replaceAll("-", ""), version: 1 }];
  return rows.map((row) => row.id === id ? { id: row.id, ...next, version: row.version + 1 } : row);
}
