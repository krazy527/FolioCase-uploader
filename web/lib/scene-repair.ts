export type Scene = Record<string, unknown> & {
  scene_id: number;
  chapter?: string;
  narration?: string;
  visual_prompt?: string;
};

export type SceneBeat = Record<string, unknown> & { beat_id: string; speaker?: string; text: string };

export type SceneFinding = {
  key: string;
  label: string;
  issue: string;
  suggestion: string;
};

export type SceneRepair = { segments: string[]; summary: string; model: string };

export const NARRATION_LIMIT = 10_000;
export const REPAIR_INSTRUCTION_LIMIT = 1_000;

export function narrationText(text: string) {
  return text.trim().replace(/\s+/g, " ");
}

export function alignedSceneBeats(scene: Scene): SceneBeat[] {
  const beats = scene.beats;
  if (!Array.isArray(beats) || beats.length < 1 || beats.length > 7 ||
      beats.some((beat) => !beat || typeof beat.beat_id !== "string" || typeof beat.text !== "string" || !beat.text.trim()) ||
      narrationText(beats.map((beat) => beat.text).join(" ")) !== narrationText(scene.narration || "")) return [];
  return beats;
}

export function savedSceneBeats(stored: Scene, edited: Scene) {
  const before = alignedSceneBeats(stored);
  const after = alignedSceneBeats(edited);
  if (!before.length || before.length !== after.length ||
      before.some((beat, index) => beat.beat_id !== after[index].beat_id)) return stored.beats;
  return before.map((beat, index) => ({ ...beat, text: after[index].text }));
}
