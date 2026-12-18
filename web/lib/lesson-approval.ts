import { createHash } from "node:crypto";
import { presets, record } from "@/lib/channel-profile";
import { storyCatalog } from "@/lib/story-profile";

export function approveLesson(input: unknown, editor: string, customIds: string[] = []) {
  const row = record(input);
  const { id, stage, instruction, rationale, episode_ids, format, language } = row;
  // An empty genre means the lesson applies to the whole format, as before genre scope existed.
  const genre = row.genre === "" ? undefined : row.genre;
  if (!editor.trim() || typeof id !== "string" || !/^[\w-]{1,90}$/.test(id) ||
      typeof stage !== "string" || !["outline", "opening", "performance", "ending"].includes(stage) ||
      typeof format !== "string" || !(Object.hasOwn(presets, format) || customIds.includes(format)) ||
      typeof language !== "string" || !/^[a-z]{2,3}(?:-[a-z0-9]{2,8}){0,3}$/i.test(language) ||
      typeof instruction !== "string" || !instruction.trim() || instruction.length > 600 ||
      typeof rationale !== "string" || !rationale.trim() || rationale.length > 600 ||
      !Array.isArray(episode_ids) || !episode_ids.length || episode_ids.length > 10 ||
      episode_ids.some((e) => typeof e !== "string" || !/^ep_[\w-]+_p[1-9]\d*$/.test(e)) ||
      (genre !== undefined && (typeof genre !== "string" || !Object.hasOwn(storyCatalog.genres, genre)))) return null;
  // Matches Python rule_digest: the genre is signed only when the lesson is genre-scoped.
  const fields = [id, stage, instruction, rationale, episode_ids, [], format, language, ...(genre ? [genre] : [])];
  const sha256 = createHash("sha256").update(JSON.stringify(fields)).digest("hex");
  return { id, stage, instruction, rationale, episode_ids, categories: [], format, language,
    ...(genre ? { genre } : {}), approval: { editor: editor.trim(), sha256 } };
}
