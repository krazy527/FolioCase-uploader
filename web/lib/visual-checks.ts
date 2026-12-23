import { record } from "@/lib/channel-profile";

export type VisualIssue = { kind: string; detail: string };
export type VisualCorrection = { scene_id: number; visual_id?: string; issues: VisualIssue[]; original: string; corrected: string };
export type VisualQaRow = { file: string; scene_id?: number; visual_id?: string; asset?: string;
  verdict: "pass" | "fail" | "unchecked";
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
  const qa = qaRows(data.visual_qa).filter((row) => !row.asset && row.scene_id === sceneId);
  return { corrections, qa, ...(typeof review.status === "string" ? { reviewStatus: review.status } : {}) };
}

function qaRows(value: unknown): VisualQaRow[] {
  return (Array.isArray(value) ? value : []).map(record)
    .filter((row) => typeof row.file === "string" && ["pass", "fail", "unchecked"].includes(String(row.verdict)))
    .map((row) => ({ file: String(row.file), verdict: row.verdict as VisualQaRow["verdict"],
      ...(typeof row.scene_id === "number" ? { scene_id: row.scene_id } : {}),
      ...(typeof row.visual_id === "string" ? { visual_id: row.visual_id } : {}),
      ...(typeof row.asset === "string" ? { asset: row.asset } : {}),
      problems: issues(row.problems), ...(typeof row.action === "string" ? { action: row.action } : {}),
      ...(typeof row.retry_verdict === "string" ? { retry_verdict: row.retry_verdict, retry_problems: issues(row.retry_problems) } : {}) }));
}

/** Image checks of the thumbnail and the Short frames, thumbnail first. */
export function assetVisualChecks(script: unknown): VisualQaRow[] {
  const order = (row: VisualQaRow) => row.asset === "thumbnail" ? "0" : String(row.asset);
  return qaRows(record(script).visual_qa).filter((row) => row.asset).sort((a, b) => order(a).localeCompare(order(b)));
}

export function assetLabel(asset: string) {
  return asset === "thumbnail" ? "Thumbnail" : /^short_\d+$/.test(asset) ? `Short image ${asset.slice(6)}` : asset;
}

export const issueLabels: Record<string, string> = {
  location: "Place", action: "Action", prop: "Prop", expression: "Expression", people_count: "People count",
  period_object: "Out-of-period object", identity: "Character look", photo_style: "Photo style",
  modern_object: "Modern object", wrong_expression: "Expression", mixed_identity: "Mixed characters",
  missing_prop: "Missing prop", wrong_location: "Place", broken_figure: "Broken figure", text_in_image: "Lettering",
};
