"use client";

import { useState } from "react";
import Link from "next/link";
import { Notice, postJson, StatusPill } from "@/components/ui";
import type { StoryReview } from "@/lib/story-approval";

type Character = { id: string; name: string; role: string; appearance_lock: string; voice?: { voice_role: string } };
type Clue = { id: string; kind: string; description: string; planted_scene_id: number; evidence?: string };
export type StoryEpisode = {
  episode_id?: string; status?: string; story_review?: StoryReview;
  script?: { story_bible?: { premise: string; characters: Character[];
    mystery?: { central_question: string; clues: Clue[]; reveal: { scene_id: number; explanation: string } } } };
};

const severityLabel = { blocker: "Blocker", revision: "Revise", suggestion: "Suggestion" } as const;

/** Story Bible, logic findings and plot similarity. Approval releases M1 to generate paid artwork. */
export function StoryReviewPanel({ episode, folderId, onSaved }: { episode: StoryEpisode; folderId: string;
  onSaved: () => Promise<void> }) {
  const review = episode.story_review;
  const bible = episode.script?.story_bible;
  const [choices, setChoices] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ text: string; failed: boolean }>();
  if (!review || !bible) return null;
  const waiting = episode.status === "awaiting_visuals";
  const undecided = review.similarity.filter((flag) => !choices[flag.key]).length;
  async function approve() {
    if (!review) return;
    setBusy(true); setNotice(undefined);
    try {
      await postJson("/api/drive", { action: "approveStory", id: folderId, review_sha256: review.review_sha256,
        similarity_decisions: choices });
      setNotice({ text: "Story approved. Run M1 again for this episode to generate artwork.", failed: false });
      await onSaved();
    } catch (error) {
      setNotice({ text: error instanceof Error ? error.message : "Could not approve the story.", failed: true });
    } finally { setBusy(false); }
  }
  return <section className="panel form-panel">
    <div className="panel-heading"><div><div className="eyebrow">STORY BIBLE</div><h2>Story review</h2>
      <p>{review.findings.length} findings · {review.similarity.length} similar plots. Approval releases M1 to generate artwork.</p></div>
      <StatusPill status={review.status} /></div>
    <div className="subtle-panel"><h3>Premise</h3><p>{bible.premise}</p></div>
    <div className="subtle-panel">
    <h3>Cast</h3>
    <ul>{bible.characters.map((row) => <li key={row.id}><b>{row.name}</b> ({row.role}{row.voice ? `, ${row.voice.voice_role} voice` : ", silent"})
      · {row.appearance_lock}</li>)}</ul>
    </div>
    {bible.mystery && <div className="subtle-panel">
      <h3>Mystery · {bible.mystery.central_question}</h3>
      <ol>{bible.mystery.clues.map((clue) => <li key={clue.id}>{clue.kind === "red_herring" ? "Red herring" : "Clue"} ·
        scene {clue.planted_scene_id} · {clue.description}{clue.evidence && <blockquote>{clue.evidence}</blockquote>}</li>)}</ol>
      <p>Reveal in scene {bible.mystery.reveal.scene_id}: {bible.mystery.reveal.explanation}</p>
    </div>}
    {(review.findings.length > 0 || review.similarity.length > 0) && <h3>Findings</h3>}
    {review.findings.map((row, i) => <div className="finding" key={i}>
      <b>{severityLabel[row.severity]} · {row.kind.replaceAll("_", " ")}</b><span>{row.issue}</span></div>)}
    {review.similarity.map((flag) => <div className="finding" key={flag.key}>
      <b>{flag.field.replaceAll("_", " ")} · {Math.round(flag.similarity * 100)}% · {flag.previous_episode}</b>
      <span>{flag.current}</span><small>{flag.previous}</small>
      <label className="field-label">Decision<select value={choices[flag.key] || ""} disabled={!waiting}
        onChange={(e) => setChoices({ ...choices, [flag.key]: e.target.value })}>
        <option value="">Choose…</option>
        <option value="distinct">Distinct enough to proceed</option>
        {flag.series_exception_available && <option value="intentional_series">Intentional series callback</option>}
      </select></label>
    </div>)}
    <details><summary>Genre review questions · {review.questions.length}</summary>
      <ol>{review.questions.map((row, i) => <li key={i}>{row.question}
        {row.evidence ? <small> · {Array.isArray(row.evidence) ? row.evidence.join(", ") : String(row.evidence)}</small> : null}</li>)}</ol>
    </details>
    {notice && <Notice tone={notice.failed ? "error" : "success"}>{notice.text} {!notice.failed && episode.episode_id &&
      <Link href={`/commands?m1_episode=${encodeURIComponent(episode.episode_id)}`}>Continue in M1 →</Link>}</Notice>}
    <div className="form-actions">
      {waiting && <button type="button" className="button primary" disabled={busy || review.status === "blocked" || undecided > 0}
        onClick={() => void approve()}>{review.status === "blocked" ? "Blocked · resubmit the story"
          : undecided ? `Decide ${undecided} similarity flag${undecided === 1 ? "" : "s"}` : "Approve story for artwork"}</button>}
      <span className="muted small">Similarity compares premise, conflict, reveal, ending and cast wording. It is a prompt to look,
        not proof of originality or plagiarism.</span>
    </div>
  </section>;
}
