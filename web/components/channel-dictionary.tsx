"use client";

import type { DictionaryEntry } from "@/lib/channel-profile";

type Props = {
  language: string;
  rows: DictionaryEntry[];
  onChange: (rows: DictionaryEntry[]) => void;
};

export function ChannelDictionary({ language, rows, onChange }: Props) {
  function edit(index: number, patch: Partial<DictionaryEntry>) {
    onChange(rows.map((row, i) => i === index ? { ...row, ...patch } : row));
  }
  return <div className="form-panel">
    <div className="panel-heading"><div><h2>Pronunciation dictionary</h2>
      <p>New drafts use these readings in Long and Short narration. Match the episode’s YouTube language code
        exactly. Captions and existing drafts keep their saved wording.</p></div>
      <span className="count-chip">{rows.length}/100</span></div>
    {!rows.length && <div className="empty-state">No pronunciations yet.</div>}
    {rows.map((row, i) => <fieldset key={i}>
      <legend>Word {i + 1}</legend>
      <div className="field-grid three">
        <label className="field-label">Original word<input required maxLength={60} placeholder="AI" value={row.word}
          onChange={(e) => edit(i, { word: e.target.value })} /></label>
        <label className="field-label">Say as one word<input required maxLength={60} placeholder="एआई" value={row.say}
          onChange={(e) => edit(i, { say: e.target.value })} /></label>
        <label className="field-label">Language code<input required maxLength={30} value={row.language}
          onChange={(e) => edit(i, { language: e.target.value })} /></label>
      </div>
      <div className="form-actions"><button type="button" className="button compact secondary" aria-label={"Remove word " + (i + 1)}
        onClick={() => onChange(rows.filter((_, index) => index !== i))}>Remove</button></div>
    </fieldset>)}
    <div className="form-actions">
      <button type="button" className="button secondary compact" disabled={rows.length >= 100}
        onClick={() => onChange([...rows, { language, word: "", say: "" }])}>+ Add pronunciation</button>
      <span className="muted small">Use Save channel settings to apply dictionary changes.</span>
    </div>
  </div>;
}
