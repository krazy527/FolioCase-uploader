import { record } from "@/lib/channel-profile";

export const storyDecisionFile = "story_decision.json";
export type SimilarityFlag = { key: string; field: string; previous_episode: string; current: string; previous: string;
  similarity: number; series_exception_available: boolean };
export type StoryFinding = { severity: "blocker" | "revision" | "suggestion"; kind: string; issue: string };
export type StoryClaim = { key: string; scene_id: number; sentence: string; marker: string };
export type ClaimDecision = { decision: "fictional" | "verified"; source?: string };
export type QuestionDecision = { answer: "yes" | "no" | "unsure"; note?: string };
export type StoryReview = { status: "pass" | "revise" | "blocked"; review_sha256: string; findings: StoryFinding[];
  similarity: SimilarityFlag[]; questions: { question: string; evidence?: unknown }[]; claims?: StoryClaim[] };
export const claimSourceLimit = 300;
export const questionNoteLimit = 300;

function claimDecisions(review: Record<string, unknown>, input: unknown) {
  const claims = Array.isArray(review.claims) ? review.claims.map(record) : [];
  const choices = record(input);
  if (Object.keys(choices).some((key) => !claims.some((claim) => claim.key === key))) return null;
  const result: Record<string, ClaimDecision> = {};
  for (const claim of claims) {
    const choice = record(choices[String(claim.key)]);
    const source = typeof choice.source === "string" ? choice.source.trim() : "";
    if (choice.decision === "fictional") result[String(claim.key)] = { decision: "fictional" };
    else if (choice.decision === "verified" && source && source.length <= claimSourceLimit) {
      result[String(claim.key)] = { decision: "verified", source };
    } else return null;
  }
  return result;
}

function questionDecisions(review: Record<string, unknown>, input: unknown) {
  const count = Array.isArray(review.questions) ? review.questions.length : 0;
  const result: Record<string, QuestionDecision> = {};
  for (const [key, raw] of Object.entries(record(input))) {
    const index = Number(key), value = record(raw);
    const note = typeof value.note === "string" ? value.note.trim() : "";
    if (!Number.isInteger(index) || index < 0 || index >= count || !["yes", "no", "unsure"].includes(String(value.answer)) ||
        note.length > questionNoteLimit) return null;
    result[key] = { answer: value.answer as QuestionDecision["answer"], ...(note ? { note } : {}) };
  }
  return result;
}

/**
 * Build the editor's story decision for M1. Mirrors Python story_review.valid_decision: the exact reviewed
 * fingerprint, no blocking findings, and one explicit decision for every similarity flag.
 */
export function storyDecision(episode: unknown, input: unknown, editor: string) {
  const saved = record(episode);
  const review = record(saved.story_review);
  const body = record(input);
  const choices = record(body.similarity_decisions);
  const flags = Array.isArray(review.similarity) ? review.similarity.map(record) : [];
  const upload = record(saved.youtube_upload);
  if (saved.status !== "awaiting_visuals" || upload.youtube_video_id || upload.approved_preview_sha256) {
    return { error: "This story has already moved past the story review." };
  }
  if (typeof review.review_sha256 !== "string" || body.review_sha256 !== review.review_sha256) {
    return { error: "The story review changed since it was opened. Reload before approving." };
  }
  if (review.status === "blocked") return { error: "Resolve the blocking story findings and resubmit the episode." };
  if (Object.keys(choices).some((key) => !flags.some((flag) => flag.key === key))) {
    return { error: "A similarity decision does not match this review." };
  }
  for (const flag of flags) {
    const choice = choices[String(flag.key)];
    if (choice !== "distinct" && !(choice === "intentional_series" && flag.series_exception_available === true)) {
      return { error: "Decide every similarity flag. A series exception needs the same series ID." };
    }
  }
  const claims = claimDecisions(review, body.claim_decisions);
  if (!claims) return { error: "Mark every real-world sentence as fiction, or as verified with its source. Edit any that are wrong." };
  const questions = questionDecisions(review, body.question_decisions);
  if (!questions) return { error: "Check the review question answers." };
  return { decision: { approved: true, review_sha256: review.review_sha256, similarity_decisions: choices,
    ...(Object.keys(claims).length ? { claim_decisions: claims } : {}),
    ...(Object.keys(questions).length ? { question_decisions: questions } : {}),
    approved_at: new Date().toISOString(), approved_by: editor } };
}
