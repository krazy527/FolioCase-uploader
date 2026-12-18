"use client";

import { useState, type FormEvent } from "react";
import { presets } from "@/lib/channel-profile";
import type { PresetList } from "@/lib/creative-presets";
import { Notice, postJson, useApi } from "@/components/ui";

export function PresetEditor() {
  const library = useApi<PresetList>("/api/creative-presets");
  const [id, setId] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [remove, setRemove] = useState(false);
  const selected = library.data?.presets.find((row) => row.id === id);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = Object.fromEntries(new FormData(event.currentTarget));
    setBusy(true);
    try {
      await postJson("/api/creative-presets", { ...fields, id, base: selected?.base ?? fields.base,
        revision: library.data?.revision, action: remove ? "remove" : "save" });
      setId(""); setRemove(false);
      await library.refresh();
      setMessage(remove ? "Removed for future episodes. Queued episodes keep their settings." : "Preset saved. Select it in Content queue.");
    } catch (error) { setMessage(error instanceof Error ? error.message : "Preset save failed."); }
    finally { setBusy(false); }
  }
  return <details className="panel form-panel">
    <summary>Creative presets · {library.data?.presets.length ?? 0}</summary>
    <p className="muted">Build a format from an existing workflow. Source requirements, audience checks and preview approval stay in place.</p>
    {library.error && <Notice tone="error">{library.error}</Notice>}
    {message && <p role="status">{message}</p>}
    {library.data && <form className="form-panel" key={id + library.data.revision} onSubmit={submit}>
      <label className="field-label">Choose a preset<select disabled={busy} value={id}
        onChange={(event) => { setId(event.target.value); setRemove(false); setMessage(""); }}>
        <option value="">Create a preset</option>
        {library.data.presets.map((row) => <option key={row.id} value={row.id}>{row.name} · v{row.version}</option>)}
      </select></label>
      <label className="field-label">1. Choose a base format<select disabled={!!selected} name="base" defaultValue={selected?.base || "custom"}>
        {Object.entries(presets).filter(([key]) => key !== "book_narration").map(([key, title]) =>
          <option key={key} value={key}>{title}</option>)}
      </select></label>
      <label className="field-label">2. Name this format<input name="name" required maxLength={60}
        placeholder="Letters from home" defaultValue={selected?.name} /></label>
      <label className="field-label">3. Describe the structure and tone<textarea required rows={4} maxLength={1200} name="writing"
        placeholder="Start with the date and greeting. Let a small everyday detail lead into a personal memory." defaultValue={selected?.writing} /></label>
      <label className="field-label">4. Add a review question<textarea name="review" required rows={2} maxLength={300}
        placeholder="Would the closing line make sense to the person receiving this letter?" defaultValue={selected?.review} /></label>
      {selected && <label><input type="checkbox" checked={remove} onChange={(e) => setRemove(e.target.checked)} /> Remove from future choices</label>}
      <button className="button primary" disabled={busy}>{remove ? "Confirm removal" : "Save preset to Drive"}</button>
    </form>}
  </details>;
}
