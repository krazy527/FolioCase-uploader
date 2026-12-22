/** Scene shot locks in episode.json, copied from the render's shot_plan.json. Mirrors src/foliocase/video/shot_locks.py. */
import { record } from "@/lib/channel-profile";

export const shotPlanFile = "shot_plan.json";

/** New shot_locks after locking or unlocking scenes; an error when the plan to lock from is missing. */
export function updateShotLocks(episode: unknown, plan: unknown, sceneIds: number[] | "all", locked: boolean,
  editor: string, now = new Date().toISOString()) {
  const saved = record(episode);
  const upload = record(saved.youtube_upload);
  if (upload.youtube_video_id) return { error: "This episode is already uploaded." };
  const scenes = Array.isArray(record(saved.script).scenes) ? (record(saved.script).scenes as Record<string, unknown>[]) : [];
  const ids = sceneIds === "all" ? scenes.map((scene) => Number(scene.scene_id)) : sceneIds;
  if (!ids.length || ids.some((id) => !scenes.some((scene) => scene.scene_id === id))) return { error: "Choose scenes from this episode." };
  const locks: Record<string, unknown> = { ...record(saved.shot_locks) };
  if (!locked) {
    for (const id of ids) delete locks[String(id)];
    return { locks };
  }
  const plans = record(plan);
  const missing = ids.filter((id) => !Array.isArray(record(plans[String(id)]).shots));
  if (missing.length) return { error: `Run a Drive Preview first: no saved shots for scene ${missing.join(", ")}.` };
  for (const id of ids) locks[String(id)] = { ...record(plans[String(id)]), source: "editor", locked_at: now, locked_by: editor };
  return { locks };
}
