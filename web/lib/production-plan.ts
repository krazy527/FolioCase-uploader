export const effects = {
  glass_clink: "Glass clink", light_switch: "Switch click", door_close: "Door closing",
  clock_tick: "Clock tick", page_rustle: "Rustling pages", footsteps: "Footsteps",
  phone_vibrate: "Phone vibration", paper_flip: "Page turn", drawer_slide: "Drawer sliding",
} as const;

export const soundSources = { auto: "Free first, then paid", freesound: "Freesound CC0 only", elevenlabs: "ElevenLabs only" } as const;
export const customKind = /^[a-z][a-z0-9_]{1,31}$/;
export const cueDurationMs = { min: 150, max: 4000 } as const;

/** Plain English description of a custom sound, with single spaces; null when it is not usable. */
export function cleanSoundPrompt(value: unknown) {
  if (typeof value !== "string") return null;
  const text = value.split(/\s+/).filter(Boolean).join(" ");
  return text.length >= 4 && text.length <= 200 && /^[\x20-\x7E]+$/.test(text) && /[A-Za-z]/.test(text) ? text : null;
}

/** Built-in sounds need no description; any other kind must describe the sound it wants. */
export function validCueSound(cue: Pick<Cue, "kind" | "prompt" | "source">) {
  const builtin = Object.hasOwn(effects, cue.kind);
  if (cue.source !== undefined && !Object.hasOwn(soundSources, cue.source)) return false;
  if (cue.prompt === undefined) return builtin && (cue.source === undefined || cue.source === "auto");
  return (builtin || customKind.test(cue.kind)) && cleanSoundPrompt(cue.prompt) === cue.prompt;
}

export type Cue = {
  kind: keyof typeof effects | string;
  prompt?: string;
  source?: keyof typeof soundSources;
  anchor: string;
  occurrence: number;
  duration_ms: number;
  offset_ms: number;
  gain_percent?: number;
  allow_trim?: boolean;
};
export type Direction = { silent: boolean; protect: string[]; cues: Cue[] };
export type ProductionPlan = { schema_version: 1; revision: number; directions: Direction[] };
export type Pronunciation = { anchor: string; occurrence: number; say: string };
export const emptyDirection = (): Direction => ({ silent: false, protect: [], cues: [] });

export function spokenWords(text: string) {
  const counts = new Map<string, number>();
  return text.split(/[\s।!?…]+/u).flatMap((token) => {
    const anchor = token.normalize("NFC").toLowerCase().replace(/ß/g, "ss").replace(/ς/g, "σ")
      .replace(/[^\p{L}\p{M}\p{N}]/gu, "");
    if (!anchor) return [];
    const occurrence = (counts.get(anchor) ?? 0) + 1;
    counts.set(anchor, occurrence);
    return [{ anchor, occurrence }];
  });
}

function inRange(value: unknown, min: number, max: number) {
  return typeof value === "number" && Number.isInteger(value) && min <= value && value <= max;
}

export function validPronunciations(input: unknown, text: string): input is Pronunciation[] {
  const words = spokenWords(text);
  const seen = new Set<number>();
  return Array.isArray(input) && input.length <= 40 && input.every((item) => {
    if (!item || Object.keys(item).length !== 3 || typeof item.say !== "string" ||
        !/^[\p{L}\p{M}\p{N}]{1,60}$/u.test(item.say) || !/[\p{L}\p{N}]/u.test(item.say)) return false;
    const index = words.findIndex((word) => word.anchor === item.anchor && word.occurrence === item.occurrence);
    if (index === -1 || seen.has(index)) return false;
    seen.add(index);
    return true;
  });
}

export function validDirections(input: unknown, scenes: { narration?: string }[]): input is Direction[] {
  return Array.isArray(input) && input.length === scenes.length && input.every((item, index) => {
    if (!item || Object.keys(item).length !== 3 || typeof item.silent !== "boolean" ||
        !Array.isArray(item.protect) || item.protect.length > 12 || !Array.isArray(item.cues) || item.cues.length > 12) return false;
    const words = spokenWords(scenes[index].narration || "");
    return item.protect.every((token: unknown) => words.some((word) => word.anchor === token)) &&
      item.cues.every((cue: Cue) => cue && Object.keys(cue).every((key) =>
        ["kind", "anchor", "occurrence", "offset_ms", "duration_ms", "gain_percent", "allow_trim", "prompt", "source"].includes(key)) &&
        (cue.gain_percent === undefined || inRange(cue.gain_percent, 0, 100)) &&
        (cue.allow_trim === undefined || typeof cue.allow_trim === "boolean") &&
        typeof cue.kind === "string" && validCueSound(cue) &&
        inRange(cue.offset_ms, -1000, 1000) && inRange(cue.duration_ms, cueDurationMs.min, cueDurationMs.max) &&
        words.some((word) => word.anchor === cue.anchor && word.occurrence === cue.occurrence));
  });
}
