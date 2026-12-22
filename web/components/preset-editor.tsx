"use client";

import { useState, type FormEvent } from "react";
import { presets } from "@/lib/channel-profile";
import type { PresetList } from "@/lib/creative-presets";
import { enabledGenres, label, mysteryTemplate } from "@/lib/story-profile";
import { Loading, Notice, postJson, useApi } from "@/components/ui";

export function PresetEditor() {
  const library = useApi<PresetList>("/api/creative-presets");
  const [id, setId] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [remove, setRemove] = useState(false);
  const [template, setTemplate] = useState(false);
  const saved = library.data?.presets.find((row) => row.id === id);
  const selected = saved ?? (template ? { ...mysteryTemplate, id: "", version: 0 } : undefined);
  const [base, setBase] = useState("");
  const currentBase = saved?.base || base || selected?.base || "custom";
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = Object.fromEntries([...new FormData(event.currentTarget)].filter(([, value]) => value !== ""));
    setBusy(true);
    try {
      await postJson("/api/creative-presets", { ...fields, id, base: saved?.base ?? fields.base,
        revision: library.data?.revision, action: remove ? "remove" : "save" });
      setId(""); setRemove(false); setTemplate(false); setBase("");
      await library.refresh();
      setMessage(remove ? "Removed for future episodes. Queued episodes keep their settings." : "Preset saved. Select it in Content queue.");
    } catch (error) { setMessage(error instanceof Error ? error.message : "Preset save failed."); }
    finally { setBusy(false); }
  }
  return <section className="panel form-panel narrow-panel">
    <div className="panel-heading"><div><div className="eyebrow">CREATIVE PRESETS</div><h2>Format presets</h2>
      <p>Build a format from an existing workflow. Source requirements, audience checks and preview approval stay in place.</p></div>
      <span className="count-chip">{library.data?.presets.length ?? 0} saved</span></div>
    {library.loading && <Loading rows={2} />}
    {library.error && <Notice tone="error">{library.error}</Notice>}
    {message && <p role="status" className="inline-status">{message}</p>}
    {library.data && !id && !template && <button type="button" className="button secondary compact"
      onClick={() => { setTemplate(true); setBase(""); }}>Start from the Mystery / Thriller / Suspense template</button>}
    {library.data && <form className="form-panel" key={id + library.data.revision + template} onSubmit={submit}>
      <label className="field-label">Choose a preset<select disabled={busy} value={id}
        onChange={(event) => { setId(event.target.value); setRemove(false); setMessage(""); setTemplate(false); setBase(""); }}>
        <option value="">Create a preset</option>
        {library.data.presets.map((row) => <option key={row.id} value={row.id}>{row.name} · v{row.version}</option>)}
      </select></label>
      <label className="field-label">1. Choose a base format<select disabled={!!saved} name="base" value={currentBase}
        onChange={(event) => setBase(event.target.value)}>
        {Object.entries(presets).filter(([key]) => key !== "book_narration").map(([key, title]) =>
          <option key={key} value={key}>{title}</option>)}
      </select></label>
      {currentBase === "original_story" && <label className="field-label">Genre · optional, pinned to every episode using this preset
        <select name="genre" defaultValue={selected?.genre || ""}>
          <option value="">General original story</option>
          {enabledGenres().map(([key, genre]) => <option key={key} value={key}>{genre.label}</option>)}
        </select></label>}
      {currentBase === "original_story" && selected?.genre && <label className="field-label">Subgenre · optional
        <select name="subgenre" defaultValue={selected?.subgenre || ""}>
          <option value="">Any</option>
          {enabledGenres().find(([key]) => key === selected.genre)?.[1].subgenres.map((key) =>
            <option key={key} value={key}>{label(key)}</option>)}
        </select></label>}
      <label className="field-label">2. Name this format<input name="name" required maxLength={60}
        placeholder="Letters from home" defaultValue={selected?.name} /></label>
      <label className="field-label">3. Describe the structure and tone<textarea required rows={4} maxLength={1200} name="writing"
        placeholder="Start with the date and greeting. Let a small everyday detail lead into a personal memory." defaultValue={selected?.writing} /></label>
      <label className="field-label">4. Add a review question<textarea name="review" required rows={2} maxLength={300}
        placeholder="Would the closing line make sense to the person receiving this letter?" defaultValue={selected?.review} /></label>
      {selected && <label className="check-field"><input type="checkbox" checked={remove} onChange={(e) => setRemove(e.target.checked)} /> Remove from future choices</label>}
      <div className="form-actions">
        <button className={remove ? "button danger" : "button primary"} disabled={busy}>{remove ? "Confirm removal" : "Save preset to Drive"}</button>
        {(id || template) && <button type="button" className="button secondary" disabled={busy}
          onClick={() => { setId(""); setRemove(false); setTemplate(false); setBase(""); setMessage(""); }}>Cancel</button>}
      </div>
    </form>}
  </section>;
}
