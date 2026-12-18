"use client";

import { useState } from "react";
import { spokenWords, validPronunciations, type Pronunciation } from "@/lib/production-plan";

type Props = { text: string; language: string; saved: Pronunciation[]; defaults?: Record<string, string>;
  onChange: (value: Pronunciation[]) => void };

export function PronunciationEditor({ text, language, saved, defaults = {}, onChange }: Props) {
  const words = spokenWords(text);
  const [index, setIndex] = useState(0);
  const [say, setSay] = useState("");
  const [message, setMessage] = useState("");
  const [saving, setSaving] = useState(false);
  const word = words[index];
  const next = [...saved.filter((p) => p.anchor !== word?.anchor || p.occurrence !== word?.occurrence), { ...word, say }];
  const valid = validPronunciations(next, text);
  async function saveDefault() {
    setSaving(true);
    setMessage("");
    try {
      const current = await fetch("/api/channel", { cache: "no-store" });
      if (!current.ok) throw new Error("Could not read the channel settings.");
      const { revision } = await current.json();
      const response = await fetch("/api/channel", {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ revision, addPronunciation: { language, word: word.anchor, say } }),
      });
      if (!response.ok) throw new Error((await response.json()).error || "Could not save this pronunciation.");
      setMessage("Saved for new " + language + " scripts. This episode is unchanged.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not update the channel dictionary.");
    } finally {
      setSaving(false);
    }
  }
  function audition() {
    const voice = window.speechSynthesis?.getVoices().find((v) => v.localService &&
      v.lang.split(/[-_]/)[0].toLowerCase() === language.split("-")[0].toLowerCase());
    if (!voice) {
      setMessage("No matching local voice is available. Use a private M2 preview to hear the actual narrator.");
      return;
    }
    const sample = new SpeechSynthesisUtterance(say);
    sample.voice = voice;
    window.speechSynthesis.speak(sample);
    setMessage("Local pronunciation sample. Check the production narrator in Drive Preview.");
  }
  return <details>
    <summary>Pronunciation · {saved.length} corrections · {Object.keys(defaults).length} dictionary words</summary>
    <p className="muted">Only the spoken version changes. Saving a correction may require a new voice take for this scene.</p>
    <div className="portal-fields">
      <label className="field-label">Original word<select value={index} onChange={(event) => { setIndex(Number(event.target.value)); setSay(""); }}>
        {words.map((w, i) => <option key={i} value={i}>{i + 1} · {w.anchor} (#{w.occurrence})</option>)}
      </select></label>
      <label className="field-label">Say as one word<input maxLength={60} value={say} onChange={(event) => setSay(event.target.value)} /></label>
    </div>
    {word && Object.hasOwn(defaults, word.anchor) && <p>Saved with this draft · {word.anchor} → {defaults[word.anchor]}</p>}
    <div className="toolbar-actions">
      <button type="button" className="button compact secondary" disabled={!valid} onClick={audition}>Hear local sample</button>
      <button type="button" className="button compact secondary" disabled={!valid} onClick={() => { onChange(next); setSay(""); }}>Apply to this occurrence</button>
      <button type="button" className="button compact secondary" disabled={saving || !valid}
        onClick={saveDefault}>{saving ? "Saving…" : "Save to dictionary for future drafts"}</button>
    </div>
    {message && <p role="status">{message}</p>}
    {saved.map((p, i) => <button type="button" key={i} className="button compact secondary"
      onClick={() => onChange(saved.filter((_, n) => n !== i))}>{p.anchor} (#{p.occurrence}) → {p.say} ×</button>)}
  </details>;
}
