"use client";

import { useState } from "react";
import { Notice, postJson } from "@/components/ui";
import type { StoryConcept, StoryProfile } from "@/lib/story-profile";
import type { HistoryMatch } from "@/lib/concept-distinctness";

type Proposed = StoryConcept & { history_match?: HistoryMatch | null };

type Props = { title: string; brief: string; profile: StoryProfile; selected?: StoryConcept;
  onSelect: (concept?: StoryConcept) => void };

/** Two or three distinct directions before writing. The chosen one is saved so retries keep it. */
export function StoryConcepts({ title, brief, profile, selected, onSelect }: Props) {
  const [concepts, setConcepts] = useState<Proposed[]>([]);
  const [compared, setCompared] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function propose() {
    setBusy(true); setError("");
    try {
      const reply = await postJson("/api/ideation", { mode: "fiction", title, brief, story_profile: profile }) as
        { concepts: Proposed[]; compared?: number };
      setConcepts(reply.concepts);
      setCompared(reply.compared ?? 0);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not propose concepts.");
    } finally { setBusy(false); }
  }
  return <section aria-label="Story concepts">
    <div className="toolbar-actions">
      <button type="button" className="button secondary compact" disabled={busy || !brief.trim()} onClick={() => void propose()}>
        {busy ? "Developing concepts…" : "Propose 2-3 story concepts"}</button>
      {selected && <button type="button" className="button secondary compact" onClick={() => onSelect(undefined)}>
        Use my brief without a concept</button>}
    </div>
    {error && <Notice tone="error">{error}</Notice>}
    {selected && <p><b>Selected concept · {selected.title || "Untitled"}</b> — {selected.premise}</p>}
    {concepts.map((concept, index) => <div className="finding" key={index}>
      <b>{concept.title}</b>
      <span>{concept.premise}</span>
      <small>Goal: {concept.protagonist_goal} · Conflict: {concept.conflict}</small>
      <small>Opening question: {concept.opening_question} · Payoff: {concept.payoff}</small>
      <small>Distinct because: {concept.distinctness} · Risks: {concept.risks}</small>
      {concept.history_match && <small className="chip accent">Close to {concept.history_match.title} ·
        {" "}{Math.round(concept.history_match.similarity * 100)}% premise overlap</small>}
      <button type="button" className="button secondary compact" onClick={() => {
        const { history_match: _match, ...chosen } = concept;
        void _match;
        onSelect(chosen);
      }}>Use this concept</button>
    </div>)}
    {!!concepts.length && <p className="muted">{compared ? `Each premise was compared with the ${compared} newest buffered and archived episodes. `
      : "No recent episodes were available to compare. "}M1 compares the written premise, conflict, reveal and cast again
      and asks you to decide each close match.</p>}
  </section>;
}
