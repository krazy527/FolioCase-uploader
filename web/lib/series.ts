/**
 * Series records (Drive `series/<series_id>/series.json`) as the portal edits them. Pure functions only: the API
 * route reads and writes Drive, and every change goes through applySeriesChange so the rules stay testable.
 */
import { createHash } from "node:crypto";

export const seriesId = /^[a-z][a-z0-9_]{0,31}$/;
export const limits = { locations: 24, rules: 8, ruleLength: 200, locationRules: 5, locationRuleLength: 160,
  locationName: 60, visualAnchor: 200, title: 100, characterName: 45, appearance: 300, wardrobe: 4, wardrobeLength: 160,
  portraitBytes: 4 * 1024 * 1024 } as const;

export type SeriesLocation = { id: string; name: string; visual_anchor: string; rules?: string[] };
export type SeriesPortrait = { file_id: string; image_file: string; appearance_sha256?: string; source_episode?: string;
  approved?: boolean; approved_at?: string; replaced_at?: string };
export type SeriesCharacter = { id: string; name: string; role?: string; age_band?: string; appearance_lock: string;
  wardrobe_rules?: string[]; voice?: { voice_role: string } };
export type SeriesEpisode = { episode_id: string; episode_number?: number; title?: string; summary?: string;
  youtube_video_id?: string; short_video_id?: string; playlist_status?: string; shorts_playlist_status?: string;
  released_at?: string };
export type SeriesRecord = {
  schema_version: 1; series_id: string; title: string; cast: SeriesCharacter[];
  characters: Record<string, SeriesPortrait>; episodes: Record<string, SeriesEpisode>;
  locations?: SeriesLocation[]; continuity_rules?: string[]; playlist_id?: string; shorts_playlist_id?: string;
  shorts_playlist?: boolean; require_portrait_approval?: boolean; [key: string]: unknown;
};
export type SeriesChange =
  | { action: "approvePortrait"; character_id: string }
  | { action: "resetPortrait"; character_id: string }
  | { action: "saveWorld"; title: string; locations: SeriesLocation[]; continuity_rules: string[];
      shorts_playlist: boolean; require_portrait_approval: boolean }
  | { action: "saveCharacter"; character_id: string; name: string; appearance_lock: string; wardrobe_rules: string[] };

export function seriesRevision(data: unknown) {
  return createHash("sha256").update(JSON.stringify(data)).digest("hex");
}

export function validRecord(data: unknown, id: string): data is SeriesRecord {
  const row = data as SeriesRecord;
  return !!row && row.schema_version === 1 && row.series_id === id && typeof row.title === "string" &&
    Array.isArray(row.cast) && typeof row.characters === "object" && typeof row.episodes === "object";
}

const clean = (value: unknown) => typeof value === "string" ? value.split(/\s+/).filter(Boolean).join(" ") : "";

function texts(value: unknown, count: number, length: number) {
  if (!Array.isArray(value) || value.length > count) return null;
  const rows = value.map(clean).filter(Boolean);
  return rows.every((row) => row.length <= length) ? [...new Set(rows)] : null;
}

function locations(value: unknown) {
  if (!Array.isArray(value) || value.length > limits.locations) return null;
  const seen = new Set<string>();
  const rows: SeriesLocation[] = [];
  for (const raw of value) {
    const id = typeof raw?.id === "string" ? raw.id : "";
    const name = clean(raw?.name), anchor = clean(raw?.visual_anchor);
    const rules = texts(raw?.rules ?? [], limits.locationRules, limits.locationRuleLength);
    if (!seriesId.test(id) || seen.has(id) || !name || name.length > limits.locationName || !anchor ||
        anchor.length > limits.visualAnchor || !rules) return null;
    seen.add(id);
    rows.push({ id, name, visual_anchor: anchor, ...(rules.length ? { rules } : {}) });
  }
  return rows;
}

/** Apply one editor change. Returns the new record and whether the old portrait file must be retired, or an error. */
export function applySeriesChange(record: SeriesRecord, change: SeriesChange, now = new Date().toISOString()):
  { record: SeriesRecord; retire?: string } | { error: string } {
  if (change.action === "approvePortrait" || change.action === "resetPortrait") {
    const portrait = record.characters[change.character_id];
    if (!portrait) return { error: "This character has no saved portrait yet." };
    if (change.action === "approvePortrait") {
      return { record: { ...record, characters: { ...record.characters,
        [change.character_id]: { ...portrait, approved: true, approved_at: now } } } };
    }
    const characters = Object.fromEntries(Object.entries(record.characters).filter(([key]) => key !== change.character_id));
    return { record: { ...record, characters }, retire: portrait.file_id };
  }
  if (change.action === "saveWorld") {
    const title = clean(change.title);
    const places = locations(change.locations);
    const rules = texts(change.continuity_rules, limits.rules, limits.ruleLength);
    if (!title || title.length > limits.title) return { error: `Use a series title of 1-${limits.title} characters.` };
    if (!places) return { error: "Check each location: a unique lowercase ID, a name, a visual anchor and up to five short rules." };
    if (!rules) return { error: `Use up to ${limits.rules} continuity rules of ${limits.ruleLength} characters or fewer.` };
    if (typeof change.shorts_playlist !== "boolean" || typeof change.require_portrait_approval !== "boolean") {
      return { error: "Choose the playlist and approval settings." };
    }
    return { record: { ...record, title, locations: places, continuity_rules: rules,
      shorts_playlist: change.shorts_playlist, require_portrait_approval: change.require_portrait_approval } };
  }
  if (change.action === "saveCharacter") {
    const index = record.cast.findIndex((row) => row.id === change.character_id);
    if (index < 0) return { error: "This character is not in the series cast." };
    const name = clean(change.name), appearance = clean(change.appearance_lock);
    const wardrobe = texts(change.wardrobe_rules, limits.wardrobe, limits.wardrobeLength);
    if (!name || name.length > limits.characterName) return { error: `Use a name of 1-${limits.characterName} characters.` };
    if (!appearance || appearance.length > limits.appearance) return { error: `Describe the appearance in 1-${limits.appearance} characters.` };
    if (!wardrobe) return { error: `Use up to ${limits.wardrobe} wardrobe rules of ${limits.wardrobeLength} characters or fewer.` };
    const before = record.cast[index];
    const cast = record.cast.map((row, i) => i === index ? { ...row, name, appearance_lock: appearance, wardrobe_rules: wardrobe } : row);
    const looksChanged = before.appearance_lock !== appearance ||
      JSON.stringify(before.wardrobe_rules ?? []) !== JSON.stringify(wardrobe);
    const portrait = record.characters[change.character_id];
    if (!looksChanged || !portrait) return { record: { ...record, cast } };
    // A new look needs a new portrait: the next released episode supplies it.
    const characters = Object.fromEntries(Object.entries(record.characters).filter(([key]) => key !== change.character_id));
    return { record: { ...record, cast, characters }, retire: portrait.file_id };
  }
  return { error: "Unknown series action." };
}

/** Portrait uploads must be JPEG (the renderer reads them as character references). */
export function validPortrait(bytes: Buffer) {
  return bytes.length > 3 && bytes.length <= limits.portraitBytes && bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff;
}
