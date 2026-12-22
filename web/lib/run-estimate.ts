/**
 * A pre-run estimate for one buffered episode: fresh artwork, portraits, narration characters and custom sounds,
 * with cached work subtracted and an optional reserve for retakes. Planning only; providers decide the real cost.
 */
import { record } from "@/lib/channel-profile";

export const reserveChoices = [0, 10, 15, 20] as const;
export const aiSoundCap = 12;
const scenePicture = /^scene[_-]?0*\d+(?:[_-][a-z0-9]+)?\.(?:jpe?g|png)$/i;

type Row = Record<string, unknown>;
const rows = (value: unknown): Row[] => Array.isArray(value) ? value.filter((row): row is Row => !!row && typeof row === "object") : [];
const text = (value: unknown) => typeof value === "string" ? value : "";

export type RunEstimate = {
  scenes: number; plannedFrames: number; imageBudget: number; cachedFrames: number; freshFrames: number;
  portraits: number; narrationCharacters: number; customSounds: number; paidSoundCap: number;
  reservePercent: number; withReserve: { frames: number; portraits: number; narrationCharacters: number };
};

export function imageBudget(content: Row, scenes: number) {
  const base = content.max_long_images === "auto" || typeof content.max_long_images !== "number" ? scenes * 5 : content.max_long_images;
  const headroom = typeof content.image_headroom_percent === "number" ? content.image_headroom_percent : 20;
  return Math.floor(base * (100 + headroom) / 100);
}

export function runEstimate(episode: unknown, brand: unknown, fileNames: string[], reservePercent = 0): RunEstimate {
  const saved = record(episode);
  const script = record(saved.script);
  const scenes = rows(script.scenes);
  const content = record(record(brand).content);
  const names = new Set(fileNames);
  const planned = scenes.reduce((sum, scene) => sum + Math.max(1, rows(scene.visual_pool).length), 0);
  const budget = imageBudget(content, scenes.length);
  const frames = Math.min(planned, budget);
  const pinned = scenes.flatMap((scene) => [text(scene.image_file), ...rows(scene.visual_pool).map((item) => text(item.image_file))]);
  const cached = Math.min(frames, new Set([...pinned.filter((name) => name && names.has(name)), ...fileNames.filter((name) => scenePicture.test(name))]).size);
  const portraits = rows(script.characters).filter((row) => !row.series_portrait && !record(row.reference).image_file).length;
  const shortBeats = rows(script.short_story);
  const narration = [...scenes.map((scene) => text(scene.narration)), ...shortBeats.map((beat) => text(beat.narration))]
    .reduce((sum, line) => sum + line.length, 0);
  const planCues = rows(record(saved.production_plan).directions).flatMap((direction) => rows(direction.cues));
  const beatCues = scenes.flatMap((scene) => rows(scene.beats).flatMap((beat) => rows(beat.sfx_triggers)));
  const customSounds = [...planCues, ...beatCues].filter((cue) => typeof cue.prompt === "string" && cue.prompt).length;
  const reserve = reserveChoices.includes(reservePercent as typeof reserveChoices[number]) ? reservePercent : 0;
  const grow = (value: number) => Math.ceil(value * (100 + reserve) / 100);
  const fresh = Math.max(0, frames - cached);
  return { scenes: scenes.length, plannedFrames: planned, imageBudget: budget, cachedFrames: cached, freshFrames: fresh,
    portraits, narrationCharacters: narration, customSounds, paidSoundCap: Math.min(customSounds, aiSoundCap),
    reservePercent: reserve, withReserve: { frames: grow(fresh), portraits: grow(portraits), narrationCharacters: grow(narration) } };
}
