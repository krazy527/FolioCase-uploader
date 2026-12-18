import { record } from "@/lib/channel-profile";

export const storyDecisionFile = "story_decision.json";
export type SimilarityFlag = { key: string; field: string; previous_episode: string; current: string; previous: string;
  similarity: number; series_exception_available: boolean };
export type StoryFinding = { severity: "blocker" | "revision" | "suggestion"; kind: string; issue: string };
export type StoryReview = { status: "pass" | "revise" | "blocked"; review_sha256: string; findings: StoryFinding[];
  similarity: SimilarityFlag[]; questions: { question: string; evidence?: unknown }[] };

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
  return { decision: { approved: true, review_sha256: review.review_sha256, similarity_decisions: choices,
    approved_at: new Date().toISOString(), approved_by: editor } };
}
