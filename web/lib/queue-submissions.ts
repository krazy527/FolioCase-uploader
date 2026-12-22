/**
 * New queue entries keep their heavy content in Drive `state/submissions/<entry id>.json`; books.json holds a light
 * entry with a checksum reference. Mirrors src/foliocase/channel/queue_submissions.py (HEAVY_KEYS, ref shape).
 */
import { createHash } from "node:crypto";
import { record } from "@/lib/channel-profile";

export const submissionsFolder = "submissions";
export const heavyKeys = ["scenes", "story_bible", "directions", "brief", "reference", "excerpt", "selected_concept", "part_plan"] as const;

export function splitEntry(entry: Record<string, unknown>) {
  const submission = record(entry.content_submission);
  const moving = heavyKeys.filter((key) => Object.hasOwn(submission, key));
  if (!Object.keys(submission).length || entry.submission_ref || !moving.length) return { entry, raw: null };
  const raw = Buffer.from(JSON.stringify(submission, null, 2), "utf8");
  const light = Object.fromEntries(Object.entries(submission).filter(([key]) => !(heavyKeys as readonly string[]).includes(key)));
  return { raw, entry: { ...entry, content_submission: light, submission_ref: { version: 1, file: `${String(entry.id)}.json`,
    sha256: createHash("sha256").update(raw).digest("hex"), bytes: raw.length, keys: [...moving].sort() } } };
}
