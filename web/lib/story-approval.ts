import { record } from "@/lib/channel-profile";
import { spokenPhrase } from "@/lib/story-bible-check";

export const storyDecisionFile = "story_decision.json";
export type SimilarityFlag = { key: string; field: string; previous_episode: string; current: string; previous: string;
  similarity: number; series_exception_available: boolean };
export type StoryFinding = { severity: "blocker" | "revision" | "suggestion"; kind: string; issue: string;
  /** What exactly is wrong, quoting the narration (clue lines). */
  detail?: string; scene_id?: number; clue_id?: string };
export type StoryClaim = { key: string; scene_id: number; sentence: string; marker: string };
export type ClaimDecision = { decision: "fictional" | "verified"; source?: string };
export type QuestionDecision = { answer: "yes" | "no" | "unsure"; note?: string };
/** Mirrors story_review.REVIEW_VERSION; a blocked review from an older version can be re-checked. */
export const storyReviewVersion = 2;
export type StoryReview = { version?: number; status: "pass" | "revise" | "blocked"; review_sha256: string; findings: StoryFinding[];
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
  if (review.status === "blocked") return { error: "Resolve the blocking findings (edit the scenes or a clue line), then re-check the story." };
  if (storyRecheckNeeded(saved)) return { error: "The story changed after this review. Re-check the story first." };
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

/** True when saving these narrations changes a story that is waiting at its review (M1 must review it again). */
export function storyEditNeedsReview(episode: unknown, before: unknown[], after: unknown[]): boolean {
  const saved = record(episode);
  return saved.status === "awaiting_visuals" && !!saved.story_review &&
    before.length === after.length && before.some((narration, index) => narration !== after[index]);
}

/** A story whose scenes were edited after its review, so a re-check in M1 is due. Mirrors story_review.review_outdated. */
export function storyRecheckNeeded(episode: unknown): boolean {
  const saved = record(episode);
  const upload = record(saved.youtube_upload);
  const review = record(saved.story_review);
  const stale = saved.story_review_outdated === true ||
    (review.status === "blocked" && review.version !== storyReviewVersion);
  return saved.status === "awaiting_visuals" && !!saved.story_review && stale &&
    !upload.youtube_video_id && !upload.approved_preview_sha256;
}

/**
 * episode.json with one clue's spoken line replaced, for a story whose narration is locked or already right.
 * The line must be spoken, as whole words, in the clue's scene; M1 then reviews the story again.
 */
export function updateClueLine(episode: unknown, clueId: unknown, line: unknown):
  { episode?: Record<string, unknown>; error?: string } {
  const saved = record(episode);
  const upload = record(saved.youtube_upload);
  if (saved.status !== "awaiting_visuals" || !saved.story_review || upload.youtube_video_id || upload.approved_preview_sha256) {
    return { error: "Only a story waiting at its review can change a clue line." };
  }
  const script = record(saved.script);
  const bible = record(script.story_bible);
  const mystery = record(bible.mystery);
  const clues = Array.isArray(mystery.clues) ? mystery.clues.map(record) : [];
  const index = clues.findIndex((clue) => clue.id === clueId);
  if (index < 0) return { error: "Choose a clue from this story." };
  const text = typeof line === "string" ? line.split(/\s+/u).filter(Boolean).join(" ") : "";
  if (!text || text.length > 200) return { error: "Enter the clue's spoken line in at most 200 characters." };
  const planted = clues[index].planted_scene_id;
  const scenes = Array.isArray(script.scenes) ? script.scenes.map(record) : [];
  const scene = scenes.find((row) => row.scene_id === planted);
  if (!scene || !spokenPhrase(String(scene.narration ?? ""), text)) {
    return { error: `Scene ${String(planted)} does not say those words. Copy whole words from its narration.` };
  }
  const nextClues = clues.map((clue, i) => i === index ? { ...clue, evidence: text } : clue);
  return { episode: { ...saved, story_review_outdated: true,
    script: { ...script, story_bible: { ...bible, mystery: { ...mystery, clues: nextClues } } } } };
}
