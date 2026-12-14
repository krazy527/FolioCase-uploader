"use client";

import { useEffect, useRef, useState } from "react";
import { alignedSceneBeats, narrationText, NARRATION_LIMIT, REPAIR_INSTRUCTION_LIMIT,
  type RepairContext, type Scene, type SceneFinding, type SceneRepair } from "@/lib/scene-repair";

type Props = {
  scene: Scene;
  finding: SceneFinding;
  previous?: string;
  next?: string;
  sources: unknown;
  episode: RepairContext;
  onClose: () => void;
  onApply: (segments: string[]) => void;
};

export function SceneRepairDialog({ scene, finding, previous, next, sources, episode, onClose, onApply }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const pending = useRef<AbortController | null>(null);
  const [instruction, setInstruction] = useState("");
  const [proposal, setProposal] = useState<SceneRepair | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const beats = alignedSceneBeats(scene);
  const original = beats.length
    ? beats.map(({ speaker, text }) => ({ speaker: speaker || "narrator", text }))
    : [{ text: scene.narration || "" }];

  useEffect(() => {
    const element = dialog.current;
    if (element && !element.open) element.showModal();
    return () => {
      pending.current?.abort();
      element?.close();
    };
  }, []);

  async function generate() {
    if (pending.current) return;
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/scene-repair", {
        method: "POST", signal: controller.signal,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          sceneId: scene.scene_id, chapter: scene.chapter, issue: finding.issue.slice(0, 2_000),
          quotedLine: finding.quotedLine, episode, visualBasis: scene.visual_basis, hookSentenceCount: scene.hook_sentence_count,
          protectedLines: [...beats.filter((beat) => beat.purpose === "qualification").map((beat) => beat.text), scene.visual_anchor],
          suggestedFix: finding.suggestion, instruction, segments: original,
          previous: previous?.slice(-450), next: next?.slice(0, 450), sources,
        }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || `Request failed (${response.status})`);
      setProposal(result);
    } catch (cause) {
      if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : "Could not generate a scene edit.");
    } finally {
      pending.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  const edited = proposal?.segments.map(narrationText);
  const changed = edited?.some((text, index) => text !== narrationText(original[index].text));
  const invalid = !edited?.every(Boolean) || edited.join(" ").length > NARRATION_LIMIT;

  return <dialog ref={dialog} className="scene-repair-dialog" aria-labelledby="scene-repair-title"
    onCancel={(event) => { event.preventDefault(); onClose(); }}>
    <div className="repair-header">
      <div><h2 id="scene-repair-title">Repair scene {scene.scene_id}</h2><p>{scene.chapter || finding.label}</p></div>
      <button type="button" className="button secondary compact" onClick={onClose}>Close</button>
    </div>
    <div className="repair-body">
      <div className="finding"><b>{finding.label}</b><span>{finding.issue}</span>
        {finding.suggestion && <small>{finding.suggestion}</small>}
      </div>
      <label className="field-label">Direction for Gemini (optional)
        <textarea rows={2} maxLength={REPAIR_INSTRUCTION_LIMIT} value={instruction} disabled={busy}
          placeholder="e.g. Keep the opening suspenseful, but make it clear this is an imagined example."
          onChange={(event) => setInstruction(event.target.value)} />
      </label>
      {error && <div className="notice error" role="alert">{error}</div>}
      {proposal && <p className="repair-summary" role="status">{proposal.summary} <small>{proposal.model}</small></p>}
      <div className="repair-comparison">
        <div className="repair-column"><h3>Current narration</h3>
          {original.map((segment, index) => <div className="repair-segment" key={index}>
            {"speaker" in segment && <small>{segment.speaker}</small>}
            <p lang="hi">{segment.text}</p>
          </div>)}
        </div>
        {proposal && <div className="repair-column"><h3>Proposed narration</h3>
          {proposal.segments.map((segment, index) => <label className={`field-label repair-segment${narrationText(segment) !== narrationText(original[index].text) ? " changed" : ""}`} key={index}>
            {"speaker" in original[index] ? original[index].speaker : "Edit proposal"}
            <textarea lang="hi" rows={4} disabled={busy} maxLength={NARRATION_LIMIT} value={segment}
              onChange={(event) => {
                const value = event.target.value;
                setProposal((current) => current && ({ ...current, segments: current.segments.map((text, i) => i === index ? value : text) }));
              }} />
          </label>)}
        </div>}
      </div>
      {proposal && !changed && <p className="muted small">No narration change to apply.</p>}
      {proposal && invalid && <p className="muted small">Keep every turn non-empty and the full scene under 10,000 characters.</p>}
    </div>
    <div className="repair-footer">
      <button type="button" className="button secondary" disabled={busy || !scene.narration?.trim()} onClick={() => void generate()}>
        {busy ? "Generating…" : proposal ? "Generate again" : "Generate repair"}
      </button>
      <button type="button" className="button primary" disabled={busy || !changed || invalid}
        onClick={() => { if (edited) onApply(edited); }}>Apply to draft</button>
    </div>
  </dialog>;
}
