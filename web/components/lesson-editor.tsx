"use client";

import { useState, type FormEvent } from "react";
import { presets, record } from "@/lib/channel-profile";
import { storyCatalog } from "@/lib/story-profile";
import { postJson, useApi } from "@/components/ui";
import type { PresetList } from "@/lib/creative-presets";

const stages = { outline: "Outline", opening: "Opening", performance: "Performance", ending: "Ending" } as const;

export function LessonEditor({ lessons, revision, review, refresh }: {
  lessons: unknown; revision: string; review: unknown; refresh: () => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const rows = record(lessons).rules;
  const library = useApi<PresetList>("/api/creative-presets");
  const formats = { ...presets, ...Object.fromEntries((library.data?.presets ?? []).map((row) => [row.id, row.name])) };
  const candidates = record(review).candidates;
  const proposals = Array.isArray(candidates) ? candidates.map(record).filter((row) => Object.hasOwn(formats, String(row.format))) : [];
  const [selection, setSelection] = useState("");
  const chosen = selection ? proposals[Number(selection)] : undefined;
  const active = Array.isArray(rows) ? rows.map(record).filter((row) => row.format && row.approval) : [];
  async function write(change: Record<string, unknown>, form?: HTMLFormElement) {
    setBusy(true);
    try {
      await postJson("/api/drive", { ...change, revision });
      await refresh();
      form?.reset();
      setSelection("");
      setMessage("Saved for future writing. Existing drafts retain their choices.");
    } catch (error) { setMessage(error instanceof Error ? error.message : "Save failed"); }
    finally { setBusy(false); }
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const rule = { ...Object.fromEntries(fields.entries()), id: crypto.randomUUID(),
      episode_ids: String(fields.get("evidence")).trim().split(/[,\s]+/) };
    void write({ action: "approveLesson", rule }, event.currentTarget);
  }
  return <div className="form-panel">
    <div className="panel-heading"><h3>Active lessons</h3><span className="count-chip">{active.length}</span></div>
    {!active.length && <div className="empty-state">No approved lessons yet. Approve one below to guide future drafts.</div>}
    {active.map((row) => <div className="finding" key={String(row.id)}>
      <b>{String(formats[String(row.format) as keyof typeof formats] || row.format)}{row.genre ? ` · ${String(row.genre)}` : ""} · {String(row.language)} · {String(row.stage)}</b>
      <p>{String(row.instruction)}</p>
      <button className="button compact secondary" disabled={busy}
        onClick={() => void write({ action: "revokeLesson", id: row.id })}>Revoke for future drafts</button>
    </div>)}
    {message && <p role="status" className="inline-status">{message}</p>}
    <details open={!active.length || proposals.length > 0}>
      <summary>Approve a lesson for future writing</summary>
      {proposals.length > 0 && <label className="field-label">Observed patterns from M3
        <select value={selection} onChange={(e) => setSelection(e.target.value)}>
          <option value="">Use my own examples</option>
          {proposals.map((row, i) => <option key={i} value={i}>
            {String(row.cut || "long")} · {String(row.format)}{row.genre ? ` · ${String(row.genre)}` : ""} · {String(row.language)} · {String(row.category)} · {String(row.finding)}
          </option>)}
        </select>
      </label>}
      <form key={selection} className="form-panel" onSubmit={submit}>
        <div className="field-grid">
          <label className="field-label">Format<select required name="format" defaultValue={String(chosen?.format || "book_narration")}>{Object.entries(formats).map(([key, label]) =>
            <option key={key} value={key}>{label}</option>)}</select></label>
          <label className="field-label">Language code<input name="language" required defaultValue={String(chosen?.language || "hi")} /></label>
          <label className="field-label">Genre scope · optional<select name="genre" defaultValue={String(chosen?.genre || "")}>
            <option value="">Every episode of this format</option>
            {Object.entries(storyCatalog.genres).map(([key, genre]) => <option key={key} value={key}>{genre.label}</option>)}
          </select></label>
          <label className="field-label">Stage<select name="stage">{Object.entries(stages).map(([key, label]) =>
            <option key={key} value={key}>{label}</option>)}</select></label>
        </div>
        <div className="field-grid">
          <label className="field-label">What to do<textarea required name="instruction" rows={3} maxLength={600} /></label>
          <label className="field-label">What worked and why<textarea required name="rationale" rows={3} maxLength={600} /></label>
        </div>
        <label className="field-label">Supporting episode IDs<input required name="evidence" placeholder="ep_example_p1"
          defaultValue={Array.isArray(chosen?.episode_ids) ? chosen.episode_ids.slice(0, 10).join(", ") : ""} /></label>
        <div className="form-actions"><button className="button primary" disabled={busy}>Approve as signed-in editor</button></div>
      </form>
    </details>
  </div>;
}
