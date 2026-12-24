"use client";

import { useState } from "react";
import Link from "next/link";
import { Notice, postJson, StatusPill } from "@/components/ui";
import {
  claimSourceLimit, questionNoteLimit, storyRecheckNeeded, type ClaimDecision, type QuestionDecision, type StoryReview,
} from "@/lib/story-approval";

type Character = { id: string; name: string; role: string; appearance_lock: string; voice?: { voice_role: string } };
type Clue = { id: string; kind: string; description: string; planted_scene_id: number; evidence?: string };
export type StoryEpisode = {
  episode_id?: string; status?: string; story_review?: StoryReview; story_review_outdated?: boolean;
  script?: { scenes?: { scene_id: number; narration?: string }[]; story_bible?: { premise: string; characters: Character[];
    mystery?: { central_question: string; clues: Clue[]; reveal: { scene_id: number; explanation: string } } } };
};

type ClaimChoice = { decision: ClaimDecision["decision"] | "remove" | ""; source?: string };

const severityLabel = { blocker: "Blocker", revision: "Revise", suggestion: "Suggestion" } as const;

/** Story Bible, logic findings and plot similarity. Approval releases M1 to generate paid artwork. */
export function StoryReviewPanel({ episode, folderId, onSaved }: { episode: StoryEpisode; folderId: string;
  onSaved: () => Promise<void> }) {
  const review = episode.story_review;
  const bible = episode.script?.story_bible;
  const [choices, setChoices] = useState<Record<string, string>>({});
  const [claims, setClaims] = useState<Record<string, ClaimChoice>>({});
  const [answers, setAnswers] = useState<Record<string, QuestionDecision>>({});
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ text: string; failed: boolean }>();
  const [lines, setLines] = useState<Record<string, string>>({});
  if (!review || !bible) return null;
  const waiting = episode.status === "awaiting_visuals";
  const undecided = review.similarity.filter((flag) => !choices[flag.key]).length;
  const claimRows = review.claims ?? [];
  const claimOpen = claimRows.filter((row) => {
    const choice = claims[row.key];
    return !choice || !choice.decision || choice.decision === "remove" || (choice.decision === "verified" && !choice.source?.trim());
  }).length;
  const toRemove = claimRows.filter((row) => claims[row.key]?.decision === "remove").length;
  const outdated = waiting && storyRecheckNeeded(episode);
  const narrationOf = (sceneId: number) => episode.script?.scenes?.find((row) => row.scene_id === sceneId)?.narration ?? "";
  const unheard = new Set(review.findings.filter((row) => row.kind === "clue_not_audible").map((row) => row.clue_id));
  async function saveLine(clueId: string) {
    setBusy(true); setNotice(undefined);
    try {
      const clue = bible?.mystery?.clues.find((row) => row.id === clueId);
      await postJson("/api/drive", { action: "setClueLine", id: folderId, clue_id: clueId, evidence: lines[clueId] ?? clue?.evidence ?? "" });
      setNotice({ text: "Clue line saved. Choose Re-check story so M1 reviews it.", failed: false });
      await onSaved();
    } catch (error) {
      setNotice({ text: error instanceof Error ? error.message : "Could not save the clue line.", failed: true });
    } finally { setBusy(false); }
  }
  async function recheck() {
    setBusy(true); setNotice(undefined);
    try {
      await postJson("/api/drive", { action: "recheckStory", id: folderId });
      setNotice({ text: "M1 is reviewing the edited story. Reload this episode in a few minutes to see the new findings.",
        failed: false });
    } catch (error) {
      setNotice({ text: error instanceof Error ? error.message : "Could not start the re-check.", failed: true });
    } finally { setBusy(false); }
  }
  async function approve() {
    if (!review) return;
    setBusy(true); setNotice(undefined);
    try {
      await postJson("/api/drive", { action: "approveStory", id: folderId, review_sha256: review.review_sha256,
        similarity_decisions: choices, claim_decisions: claims, question_decisions: answers });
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
    {outdated && <Notice>These findings may be out of date: the story or the checks changed after this review. Re-check the
      story: M1 reviews it again and stops here for your approval.
      <button type="button" className="button secondary" disabled={busy} onClick={() => void recheck()}>Re-check story</button></Notice>}
    <div className="subtle-panel"><h3>Premise</h3><p>{bible.premise}</p></div>
    <div className="subtle-panel">
    <h3>Cast</h3>
    <ul>{bible.characters.map((row) => <li key={row.id}><b>{row.name}</b> ({row.role}{row.voice ? `, ${row.voice.voice_role} voice` : ", silent"})
      · {row.appearance_lock}</li>)}</ul>
    </div>
    {bible.mystery && <div className="subtle-panel">
      <h3>Mystery · {bible.mystery.central_question}</h3>
      <ol>{bible.mystery.clues.map((clue) => <li key={clue.id}>{clue.kind === "red_herring" ? "Red herring" : "Clue"} ·
        scene {clue.planted_scene_id} · {clue.description}{clue.evidence && <blockquote>{clue.evidence}</blockquote>}
        {waiting && unheard.has(clue.id) && <div className="clue-line">
          <label className="field-label">Line the listener hears in scene {clue.planted_scene_id}
            <input maxLength={200} disabled={busy} value={lines[clue.id] ?? clue.evidence ?? ""}
              onChange={(e) => setLines({ ...lines, [clue.id]: e.target.value })} />
            <small>Copy whole words that scene {clue.planted_scene_id} actually says, or edit the scene instead.</small></label>
          {narrationOf(clue.planted_scene_id) && <blockquote className="scene-quote">
            <b>Scene {clue.planted_scene_id} says</b>{narrationOf(clue.planted_scene_id)}</blockquote>}
          <button type="button" className="button secondary compact" disabled={busy || !(lines[clue.id] ?? clue.evidence ?? "").trim()}
            onClick={() => void saveLine(clue.id)}>Use this line</button>
        </div>}</li>)}</ol>
      <p>Reveal in scene {bible.mystery.reveal.scene_id}: {bible.mystery.reveal.explanation}</p>
    </div>}
    {(review.findings.length > 0 || review.similarity.length > 0) && <h3>Findings</h3>}
    {review.findings.map((row, i) => <div className="finding" key={i}>
      <b>{severityLabel[row.severity]} · {row.kind.replaceAll("_", " ")}</b><span>{row.issue}</span>
      {row.detail && <small>{row.detail}</small>}</div>)}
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
    {claimRows.length > 0 && <div className="subtle-panel">
      <h3>Real-world statements · {claimRows.length}</h3>
      <p>These sentences read like facts about the real world. Mark each as part of the fiction, or as verified with a source.
        Anything wrong must be edited before approval.</p>
      {claimRows.map((row) => {
        const choice = claims[row.key] ?? { decision: "" };
        return <div className={`finding ${choice.decision === "remove" ? "blocker" : ""}`} key={row.key}>
          <b>Scene {row.scene_id} · {row.marker}</b><span>{row.sentence}</span>
          <div className="field-grid">
            <label className="field-label">Decision<select value={choice.decision} disabled={!waiting}
              onChange={(e) => setClaims({ ...claims, [row.key]: { ...choice, decision: e.target.value as typeof choice.decision } })}>
              <option value="">Choose…</option>
              <option value="fictional">Part of the fiction · not a real-world claim</option>
              <option value="verified">True · I checked a source</option>
              <option value="remove">Not accurate · edit the script</option>
            </select></label>
            {choice.decision === "verified" && <label className="field-label">Source<input maxLength={claimSourceLimit} disabled={!waiting}
              value={choice.source ?? ""} placeholder="Book, report or URL"
              onChange={(e) => setClaims({ ...claims, [row.key]: { ...choice, source: e.target.value } })} /></label>}
          </div>
        </div>;
      })}
    </div>}
    {review.questions.length > 0 && <details open={waiting}><summary>Genre review questions · {Object.keys(answers).length}/{review.questions.length} answered</summary>
      <ol>{review.questions.map((row, i) => {
        const answer = answers[String(i)];
        return <li key={i}><span>{row.question}</span>
          {row.evidence ? <small> · {Array.isArray(row.evidence) ? row.evidence.join(", ") : String(row.evidence)}</small> : null}
          <div className="segmented" role="group" aria-label={`Answer question ${i + 1}`}>
            {(["yes", "no", "unsure"] as const).map((value) => <button key={value} type="button" disabled={!waiting}
              aria-pressed={answer?.answer === value}
              onClick={() => setAnswers({ ...answers, [String(i)]: { ...answer, answer: value } })}>{value === "unsure" ? "Not sure" : value === "yes" ? "Yes" : "No"}</button>)}
          </div>
          {answer && answer.answer !== "yes" && <input aria-label={`Note for question ${i + 1}`} maxLength={questionNoteLimit} disabled={!waiting}
            value={answer.note ?? ""} placeholder="What should change?" onChange={(e) => setAnswers({ ...answers, [String(i)]: { ...answer, note: e.target.value } })} />}
        </li>;
      })}</ol>
      {Object.values(answers).some((row) => row.answer === "no") && <p className="muted small">A “No” answer is saved with the approval for the
        editorial record. Consider resubmitting the story if it affects the plot.</p>}
    </details>}
    {notice && <Notice tone={notice.failed ? "error" : "success"}>{notice.text} {!notice.failed && episode.episode_id &&
      <Link href={`/commands?m1_episode=${encodeURIComponent(episode.episode_id)}`}>Continue in M1 →</Link>}</Notice>}
    <div className="form-actions">
      {waiting && <button type="button" className="button primary"
        disabled={busy || outdated || review.status === "blocked" || undecided > 0 || claimOpen > 0}
        onClick={() => void approve()}>{outdated ? "Re-check the story first"
          : review.status === "blocked" ? "Blocked · edit the scenes, then re-check"
          : toRemove ? "Edit the inaccurate statements first"
          : undecided ? `Decide ${undecided} similarity flag${undecided === 1 ? "" : "s"}`
          : claimOpen ? `Decide ${claimOpen} real-world statement${claimOpen === 1 ? "" : "s"}` : "Approve story for artwork"}</button>}
      <span className="muted small">Similarity compares premise, conflict, reveal, ending and cast wording. It is a prompt to look,
        not proof of originality or plagiarism.</span>
    </div>
  </section>;
}
