"use client";

import { useState } from "react";
import { Notice } from "@/components/ui";
import { narrationText, repairRequest, repairSegments, sceneWithSegments, type RepairContext, type Scene, type SceneFinding,
  type SceneRepair } from "@/lib/scene-repair";

export const MAX_AUTO_REPAIRS = 8;
export type RepairTarget = { scene: Scene; finding: SceneFinding };
type Outcome = { target: RepairTarget; status: "ready" | "editor" | "failed"; summary: string; segments?: string[];
  changed: number[] };

/**
 * One targeted pass over the scene findings: each finding gets one localized Gemini repair, the result is checked,
 * and the editor picks which repairs to stage. Nothing reaches Drive until Save edits.
 */
export function AutoRepairPanel({ targets, scenes, sources, episode, disabled, onApply }: {
  targets: RepairTarget[]; scenes: Scene[]; sources: unknown; episode: RepairContext; disabled: boolean;
  onApply: (repairs: { scene: Scene; segments: string[]; key: string }[]) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState(0);
  const [outcomes, setOutcomes] = useState<Outcome[]>([]);
  const [chosen, setChosen] = useState<Record<string, boolean>>({});
  const batch = targets.slice(0, MAX_AUTO_REPAIRS);

  async function run() {
    setBusy(true); setOutcomes([]); setProgress(0);
    const results: Outcome[] = [];
    // Repairs of the same scene build on each other, so they run in order.
    const latest = new Map<number, Scene>();
    for (const [index, target] of batch.entries()) {
      const scene = latest.get(target.scene.scene_id) ?? target.scene;
      const position = scenes.findIndex((row) => row.scene_id === scene.scene_id);
      try {
        const response = await fetch("/api/scene-repair", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify(repairRequest(scene, target.finding, { sources, episode,
            previous: scenes[position - 1]?.narration, next: scenes[position + 1]?.narration })) });
        const reply = await response.json() as SceneRepair & { error?: string };
        if (!response.ok) throw new Error(reply.error || `Request failed (${response.status})`);
        const before = repairSegments(scene).map((row) => narrationText(row.text));
        const after = reply.segments.map(narrationText);
        const changed = after.flatMap((text, i) => text !== before[i] ? [i] : []);
        const quoteGone = target.finding.quotedLine && !after.join(" ").includes(narrationText(target.finding.quotedLine));
        if (!changed.length) {
          results.push({ target: { ...target, scene }, status: "editor", summary: reply.summary || "No local edit fits this finding.", changed });
        } else {
          latest.set(scene.scene_id, sceneWithSegments(scene, after));
          results.push({ target: { ...target, scene }, status: "ready", segments: after, changed,
            summary: `${reply.summary}${target.finding.quotedLine && !quoteGone ? " The quoted line is still present; recheck it." : ""}` });
        }
      } catch (error) {
        results.push({ target, status: "failed", summary: error instanceof Error ? error.message : "Repair failed.", changed: [] });
      }
      setProgress(index + 1);
      setOutcomes([...results]);
    }
    setChosen(Object.fromEntries(results.filter((row) => row.status === "ready").map((row) => [row.target.finding.key, true])));
    setBusy(false);
  }

  function apply() {
    // Several findings in one scene: the last ready repair already contains the earlier ones.
    const byScene = new Map<number, { scene: Scene; segments: string[]; key: string }>();
    for (const row of outcomes) {
      if (row.status === "ready" && row.segments && chosen[row.target.finding.key]) {
        const original = byScene.get(row.target.scene.scene_id)?.scene ?? scenes.find((scene) => scene.scene_id === row.target.scene.scene_id)!;
        byScene.set(row.target.scene.scene_id, { scene: original, segments: row.segments, key: row.target.finding.key });
      }
    }
    onApply([...byScene.values()]);
    setOutcomes([]);
  }

  const ready = outcomes.filter((row) => row.status === "ready").length;
  const remaining = outcomes.filter((row) => row.status !== "ready");
  return <section className="panel form-panel">
    <div className="panel-heading"><div><h2>Auto-repair</h2>
      <p>One targeted pass: each scene finding gets one small Gemini edit. You choose which edits to keep; then Save edits
        and request a recheck.</p></div>
      <span className="count-chip">{batch.length}{targets.length > batch.length ? ` of ${targets.length}` : ""} findings</span></div>
    {!outcomes.length && <div className="form-actions">
      <button type="button" className="button primary" disabled={disabled || busy || !batch.length} onClick={() => void run()}>
        {busy ? `Repairing ${progress}/${batch.length}…` : `Auto-repair ${batch.length} finding${batch.length === 1 ? "" : "s"}`}</button>
      {disabled && <span className="muted small">Save or discard your edits first.</span>}
    </div>}
    {busy && outcomes.length > 0 && <p className="muted small">Repairing {progress}/{batch.length}…</p>}
    {outcomes.map((row) => <div className={`finding ${row.status === "ready" ? "" : "blocker"}`} key={row.target.finding.key}>
      <b>Scene {row.target.scene.scene_id} · {row.target.finding.label} · {row.status === "ready" ? "Repaired"
        : row.status === "editor" ? "Needs the editor" : "Failed"}</b>
      <span>{row.target.finding.issue}</span>
      <small>{row.summary}</small>
      {row.status === "ready" && row.segments && <>
        {row.changed.map((index) => <p key={index} className="repair-diff"><span className="muted">Before:</span>{" "}
          {narrationText(repairSegments(row.target.scene)[index].text)}<br /><span className="muted">After:</span> {row.segments![index]}</p>)}
        <label className="check-field"><input type="checkbox" checked={!!chosen[row.target.finding.key]}
          onChange={(event) => setChosen({ ...chosen, [row.target.finding.key]: event.target.checked })} /> Keep this repair</label>
      </>}
    </div>)}
    {!busy && outcomes.length > 0 && <>
      {remaining.length > 0 && <Notice>{remaining.length} finding{remaining.length === 1 ? "" : "s"} still need you: open them with
        Repair with Gemini to give an instruction, or edit the scene directly.</Notice>}
      <div className="form-actions">
        <button type="button" className="button primary" disabled={!Object.values(chosen).some(Boolean)} onClick={apply}>
          Stage {Object.values(chosen).filter(Boolean).length} of {ready} repairs</button>
        <button type="button" className="button secondary" onClick={() => setOutcomes([])}>Discard results</button>
      </div>
    </>}
  </section>;
}
