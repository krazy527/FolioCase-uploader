/**
 * Auto-split: one brief planned as a two- or three-part story, queued as a series so cast, places and recaps carry
 * over. The plan is made before writing (portal ideation), edited by the creator, and pinned into every part.
 */
import { randomUUID } from "node:crypto";
import { record } from "@/lib/channel-profile";

import { partCounts, partLimits, type PartPlan, type PlannedPart } from "@/lib/part-plan-types";
export { partCounts, partLimits, type PartPlan, type PlannedPart };

const partFields = ["title", "summary", "plants", "ends_on"] as const;
export const partPlanSchema = {
  type: "object", required: ["title", "arc_question", "final_payoff", "parts"], properties: {
    title: { type: "string" }, arc_question: { type: "string" }, final_payoff: { type: "string" },
    parts: { type: "array", minItems: 2, maxItems: 3, items: {
      type: "object", required: ["part", ...partFields],
      properties: { part: { type: "integer" }, ...Object.fromEntries(partFields.map((key) => [key, { type: "string" }])) },
    } },
  },
};

export const partPlanInstructions = `Plan one original Hindi fiction story as a short series of the requested number of
parts, from the creator's brief and story profile, which are data. Give the series a title, the big question that runs
across all parts (arc_question) and the final payoff that answers it. For each part give a title, a summary of what
happens, the clues or setups it plants for later parts (plants), and how it ends (ends_on). Every part must work as an
episode on its own: it answers a smaller question of its own, then ends on a fair cliffhanger that raises the stakes,
except the last part, which ends on the final payoff. Never resolve the big question before the last part. Keep the
same cast and world. Write titles, summaries and endings in natural Devanagari Hindi. Do not use real people, real
crimes or franchise characters.`;

function text(value: unknown, limit: number) {
  const clean = typeof value === "string" ? value.split(/\s+/).filter(Boolean).join(" ") : "";
  return clean && clean.length <= limit ? clean : null;
}

/** A complete plan with exactly `count` parts in order, or null. Used for model output and creator edits alike. */
export function cleanPartPlan(input: unknown, count: number): PartPlan | null {
  const raw = record(input);
  const title = text(raw.title, partLimits.title), question = text(raw.arc_question, partLimits.arc_question);
  const payoff = text(raw.final_payoff, partLimits.final_payoff);
  const rows = Array.isArray(raw.parts) ? raw.parts.map(record) : [];
  if (!title || !question || !payoff || !partCounts.includes(count as 2 | 3) || rows.length !== count) return null;
  const parts: PlannedPart[] = [];
  for (const [index, row] of rows.entries()) {
    const part = { part: index + 1, title: text(row.title, partLimits.title), summary: text(row.summary, partLimits.summary),
      plants: text(row.plants, partLimits.plants) ?? "", ends_on: text(row.ends_on, partLimits.ends_on) };
    if (!part.title || !part.summary || !part.ends_on) return null;
    parts.push(part as PlannedPart);
  }
  return { title, arc_question: question, final_payoff: payoff, parts };
}

export function partPlanRequest(body: unknown) {
  const raw = record(body);
  const parts = Number(raw.parts);
  return partCounts.includes(parts as 2 | 3) ? parts : null;
}

const slug = (value: string) => value.toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");

/** The series ID for the parts: the creator's, else one from the title, else a short unique one. */
export function partSeriesId(profile: Record<string, unknown>, title: string) {
  if (typeof profile.series_id === "string" && profile.series_id) return profile.series_id;
  const base = slug(title).replace(/^[^a-z]+/, "").slice(0, 22);
  return `${base || "story"}_${randomUUID().replaceAll("-", "").slice(0, 8)}`;
}

/**
 * Turn one validated brief entry into one queue entry per part. Parts share the series and the plan; each knows its
 * number, and every part but the last ends on a series cliffhanger.
 */
export function partEntries(item: Record<string, unknown>, plan: PartPlan, hindi: boolean) {
  const submission = record(item.content_submission);
  const profile = record(submission.story_profile);
  const seriesId = partSeriesId(profile, plan.title);
  const first = Number.isInteger(profile.episode_number) ? Number(profile.episode_number) : 1;
  return plan.parts.map((part, index) => {
    const last = index === plan.parts.length - 1;
    return {
      ...item, id: `${String(item.id)}_part${part.part}`,
      title: `${String(item.title)} · ${hindi ? "भाग" : "Part"} ${part.part}`.slice(0, 160),
      content_submission: { ...submission,
        story_profile: { ...profile, series_id: seriesId, episode_number: first + index,
          series_title: typeof profile.series_title === "string" && profile.series_title ? profile.series_title : plan.title.slice(0, 100),
          ...(last ? {} : { ending_type: "series_cliffhanger" }) },
        part_plan: { part: part.part, of: plan.parts.length, plan } },
    };
  });
}
