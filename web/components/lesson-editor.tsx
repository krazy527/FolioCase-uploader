"use client";

import { useState, type FormEvent } from "react";
import { presets, record } from "@/lib/channel-profile";
import { postJson } from "@/components/ui";

export function LessonEditor({ lessons, revision, refresh }: { lessons: unknown; revision: string; refresh: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const rows = record(lessons).rules;
  const active = Array.isArray(rows) ? rows.map(record).filter((row) => row.format && row.approval) : [];
  async function write(change: Record<string, unknown>, form?: HTMLFormElement) {
    setBusy(true);
    try {
      await postJson("/api/drive", { ...change, revision });
      await refresh();
      form?.reset();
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
  return <details>
    <summary>Approve a lesson for future writing</summary>
    <form className="form-panel" onSubmit={submit}>
      <label className="field-label">Format<select name="format">{Object.entries(presets).map(([key, label]) =>
        <option key={key} value={key}>{label}</option>)}</select></label>
      <label className="field-label">Language code<input name="language" required defaultValue="hi" /></label>
      <label className="field-label">Stage<select name="stage">{["outline", "opening", "performance", "ending"].map((key) =>
        <option key={key}>{key}</option>)}</select></label>
      <label className="field-label">What to do<textarea required name="instruction" maxLength={600} /></label>
      <label className="field-label">What worked and why<textarea required name="rationale" maxLength={600} /></label>
      <label className="field-label">Supporting episode IDs<input required name="evidence" placeholder="ep_example_p1" /></label>
      <button className="button primary" disabled={busy}>Approve as signed-in editor</button>
    </form>
    {message && <p role="status">{message}</p>}
    {active.map((row) => <div className="finding" key={String(row.id)}>
      <b>{String(row.format)} · {String(row.language)} · {String(row.stage)}</b>
      <p>{String(row.instruction)}</p>
      <button className="button compact secondary" disabled={busy}
        onClick={() => void write({ action: "revokeLesson", id: row.id })}>Revoke for future drafts</button>
    </div>)}
  </details>;
}
