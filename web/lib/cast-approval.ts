/**
 * The editor's portrait decision for M1 (Drive `cast_decision.json`). Mirrors src/foliocase/artwork/cast_gate.py:
 * approval names the exact portrait fingerprint; a retake bumps one character's take so M1 redraws it.
 */
import { record } from "@/lib/channel-profile";

export const castDecisionFile = "cast_decision.json";
export const maxRetakes = 9;
export type CastPortrait = { character_id: string; name: string; image_file: string; appearance?: string };
export type CastReview = { fingerprint: string; portraits: CastPortrait[]; retakes?: Record<string, number>; approved?: boolean };

export function castDecision(episode: unknown, input: unknown, editor: string, now = new Date().toISOString()) {
  const saved = record(episode);
  const review = record(saved.cast_review);
  const body = record(input);
  const portraits = Array.isArray(review.portraits) ? review.portraits.map(record) : [];
  const retakes = Object.fromEntries(Object.entries(record(review.retakes))
    .filter(([, value]) => Number.isInteger(value) && Number(value) > 0 && Number(value) <= maxRetakes)) as Record<string, number>;
  if (saved.status !== "awaiting_visuals" || !portraits.length || review.approved === true) {
    return { error: "These portraits are no longer waiting for approval." };
  }
  if (body.action === "approveCast") {
    if (body.fingerprint !== review.fingerprint) return { error: "The portraits changed since they were opened. Reload before approving." };
    return { decision: { approved: true, fingerprint: review.fingerprint, retakes, approved_at: now, approved_by: editor } };
  }
  if (body.action === "retakePortrait") {
    const id = typeof body.character_id === "string" ? body.character_id : "";
    if (!portraits.some((row) => row.character_id === id)) return { error: "Choose a portrait from this episode." };
    const take = (retakes[id] ?? 0) + 1;
    if (take > maxRetakes) return { error: `This character already has ${maxRetakes} retakes. Edit the appearance in the Story Bible instead.` };
    return { decision: { approved: false, retakes: { ...retakes, [id]: take }, requested_at: now, requested_by: editor } };
  }
  return { error: "Unknown cast action." };
}
