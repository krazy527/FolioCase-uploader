import { record } from "@/lib/channel-profile";

export type VisualIssue = { kind: string; detail: string };
export type VisualCorrection = { scene_id: number; visual_id?: string; issues: VisualIssue[]; original: string; corrected: string };
export type VisualQaRow = { file: string; scene_id?: number; visual_id?: string; verdict: "pass" | "fail";
  problems: VisualIssue[]; action?: string; retry_verdict?: string; retry_problems?: VisualIssue[] };
export type SceneVisualChecks = { corrections: VisualCorrection[]; qa: VisualQaRow[]; reviewStatus?: string };

function issues(value: unknown): VisualIssue[] {
  return Array.isArray(value) ? value.map(record).filter((row) => typeof row.kind === "string")
    .map((row) => ({ kind: String(row.kind), detail: typeof row.detail === "string" ? row.detail : "" })) : [];
}

/** The prompt review and image checks M1 recorded on the script, for one scene (written by artwork/visual_review.py and image_qa.py). */
export function sceneVisualChecks(script: unknown, sceneId: number): SceneVisualChecks {
  const data = record(script);
  const review = record(data.visual_review);
  const corrections = (Array.isArray(review.corrections) ? review.corrections : []).map(record)
    .filter((row) => row.scene_id === sceneId && typeof row.original === "string" && typeof row.corrected === "string")
    .map((row) => ({ scene_id: sceneId, ...(typeof row.visual_id === "string" ? { visual_id: row.visual_id } : {}),
      issues: issues(row.issues), original: String(row.original), corrected: String(row.corrected) }));
  const qa = (Array.isArray(data.visual_qa) ? data.visual_qa : []).map(record)
    .filter((row) => row.scene_id === sceneId && typeof row.file === "string" && (row.verdict === "pass" || row.verdict === "fail"))
    .map((row) => ({ file: String(row.file), scene_id: sceneId, verdict: row.verdict as "pass" | "fail",
      ...(typeof row.visual_id === "string" ? { visual_id: row.visual_id } : {}),
      problems: issues(row.problems), ...(typeof row.action === "string" ? { action: row.action } : {}),
      ...(typeof row.retry_verdict === "string" ? { retry_verdict: row.retry_verdict, retry_problems: issues(row.retry_problems) } : {}) }));
  return { corrections, qa, ...(typeof review.status === "string" ? { reviewStatus: review.status } : {}) };
}

export const issueLabels: Record<string, string> = {
  location: "Place", action: "Action", prop: "Prop", expression: "Expression", people_count: "People count",
  period_object: "Out-of-period object", identity: "Character look", photo_style: "Photo style",
  modern_object: "Modern object", wrong_expression: "Expression", mixed_identity: "Mixed characters",
  missing_prop: "Missing prop", wrong_location: "Place", broken_figure: "Broken figure", text_in_image: "Lettering",
};
