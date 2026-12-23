/** Saved script versions in an episode folder (`episode_history/`), written before every Buffer save. */
import { record } from "@/lib/channel-profile";
import { withStoryHolds, type Direction } from "@/lib/production-plan";

export const historyFolder = "episode_history";
export const historyLimit = 20;
export const historyPattern = /^\d{8}T\d{6}Z\.json$/;

export function historyName(at: Date) {
  return at.toISOString().replace(/[-:]/g, "").replace(/\.\d{3}Z$/, "Z") + ".json";
}

/** Only what a restore needs: the scenes and the authored sound plan, plus when and from which edit. */
export function historySnapshot(episode: unknown) {
  const saved = record(episode);
  return { saved_at: new Date().toISOString(), creator_edit_id: saved.creator_edit_id ?? null,
    scenes: record(saved.script).scenes ?? [], production_plan: saved.production_plan ?? null };
}

/** Rebuild the editable episode from a snapshot, keeping everything else as it is now. */
export function restoredEpisode(current: unknown, snapshot: unknown) {
  const now = record(current), old = record(snapshot);
  const scenes = Array.isArray(record(now.script).scenes) ? record(now.script).scenes as Record<string, unknown>[] : [];
  const oldScenes = Array.isArray(old.scenes) ? old.scenes as Record<string, unknown>[] : [];
  if (!scenes.length || oldScenes.length !== scenes.length || oldScenes.some((row, i) => row.scene_id !== scenes[i].scene_id)) return null;
  const directions = old.production_plan && now.production_plan ? record(old.production_plan).directions : undefined;
  const restoredDirections = Array.isArray(directions) ? directions as Direction[] : undefined;
  return { ...now, script: { ...record(now.script), scenes: scenes.map((scene, i) => {
    const restored = { ...scene,
      narration: oldScenes[i].narration, visual_prompt: oldScenes[i].visual_prompt,
      ...(oldScenes[i].pronunciations ? { pronunciations: oldScenes[i].pronunciations } : {}) };
    // Story-sound holds follow the restored cues.
    return restoredDirections ? withStoryHolds(restored, restoredDirections[i]) : restored;
  }) },
    ...(directions !== undefined ? { production_plan: { ...record(now.production_plan), directions } } : {}) };
}
