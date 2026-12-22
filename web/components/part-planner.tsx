"use client";

import { useState } from "react";
import { Notice, postJson } from "@/components/ui";
import type { StoryProfile } from "@/lib/story-profile";
import { partLimits, type PartPlan, type PlannedPart } from "@/lib/part-plan-types";

type Props = { title: string; brief: string; profile: StoryProfile; parts: number; plan?: PartPlan;
  onChange: (parts: number, plan?: PartPlan) => void };

/** Split one brief into a planned two- or three-part story. The plan stays editable until it is queued. */
export function PartPlanner({ title, brief, profile, parts, plan, onChange }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function propose() {
    setBusy(true); setError("");
    try {
      const reply = await postJson("/api/ideation", { mode: "parts", title, brief, story_profile: profile, parts }) as { plan: PartPlan };
      onChange(parts, reply.plan);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not plan the parts.");
    } finally { setBusy(false); }
  }
  const edit = (change: Partial<PartPlan>) => plan && onChange(parts, { ...plan, ...change });
  const part = (index: number, change: Partial<PlannedPart>) =>
    plan && edit({ parts: plan.parts.map((row, i) => i === index ? { ...row, ...change } : row) });
  return <div className="subtle-panel" aria-label="Story parts">
    <div className="panel-heading"><h3>Story length</h3>
      <div className="segmented" role="group" aria-label="Number of parts">
        {[1, 2, 3].map((count) => <button key={count} type="button" aria-pressed={parts === count}
          onClick={() => onChange(count, undefined)}>{count === 1 ? "One episode" : `${count} parts`}</button>)}
      </div></div>
    {parts > 1 && <>
      <p>The story is planned as {parts} episodes of one series: each part answers its own question and ends on a
        cliffhanger, and the last part delivers the payoff. Part 2 is written after part 1 is released, with the same
        cast and a short recap.</p>
      <div className="form-actions">
        <button type="button" className="button secondary compact" disabled={busy || !brief.trim()} onClick={() => void propose()}>
          {busy ? "Planning…" : plan ? "Plan again" : `Plan the ${parts} parts`}</button>
        {!brief.trim() && <span className="muted small">Write the brief first.</span>}
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      {plan && <div className="form-panel">
        <div className="field-grid">
          <label className="field-label">Series title<input maxLength={partLimits.title} value={plan.title}
            onChange={(event) => edit({ title: event.target.value })} /></label>
          <label className="field-label">Big question across all parts<input maxLength={partLimits.arc_question} value={plan.arc_question}
            onChange={(event) => edit({ arc_question: event.target.value })} /></label>
        </div>
        {plan.parts.map((row, index) => <fieldset key={row.part}>
          <legend>Part {row.part}</legend>
          <label className="field-label">Title<input maxLength={partLimits.title} value={row.title}
            onChange={(event) => part(index, { title: event.target.value })} /></label>
          <label className="field-label">What happens<textarea rows={3} maxLength={partLimits.summary} value={row.summary}
            onChange={(event) => part(index, { summary: event.target.value })} /></label>
          <div className="field-grid">
            <label className="field-label">Plants for later parts<input maxLength={partLimits.plants} value={row.plants}
              onChange={(event) => part(index, { plants: event.target.value })} /></label>
            <label className="field-label">{index === plan.parts.length - 1 ? "Final payoff ending" : "Cliffhanger ending"}
              <input maxLength={partLimits.ends_on} value={row.ends_on} onChange={(event) => part(index, { ends_on: event.target.value })} /></label>
          </div>
        </fieldset>)}
        <label className="field-label">Final payoff<input maxLength={partLimits.final_payoff} value={plan.final_payoff}
          onChange={(event) => edit({ final_payoff: event.target.value })} /></label>
      </div>}
    </>}
  </div>;
}
