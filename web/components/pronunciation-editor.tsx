"use client";

import { useState } from "react";
import { spokenWords, validPronunciations, type Pronunciation } from "@/lib/production-plan";

type Props = { text: string; language: string; saved: Pronunciation[]; onChange: (value: Pronunciation[]) => void };

export function PronunciationEditor({ text, language, saved, onChange }: Props) {
  const words = spokenWords(text);
  const [index, setIndex] = useState(0);
  const [say, setSay] = useState("");
  const [message, setMessage] = useState("");
  const word = words[index];
  const next = [...saved.filter((p) => p.anchor !== word?.anchor || p.occurrence !== word?.occurrence), { ...word, say }];
  const valid = validPronunciations(next, text);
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
    <summary>Pronunciation · {saved.length} corrections</summary>
    <p className="muted">Only the spoken version changes. Saving a correction may require a new voice take for this scene.</p>
    <div className="portal-fields">
      <label className="field-label">Original word<select value={index} onChange={(event) => { setIndex(Number(event.target.value)); setSay(""); }}>
        {words.map((w, i) => <option key={i} value={i}>{i + 1} · {w.anchor} (#{w.occurrence})</option>)}
      </select></label>
      <label className="field-label">Say as one word<input maxLength={60} value={say} onChange={(event) => setSay(event.target.value)} /></label>
    </div>
    <div className="toolbar-actions">
      <button type="button" className="button compact secondary" disabled={!valid} onClick={audition}>Hear local sample</button>
      <button type="button" className="button compact secondary" disabled={!valid} onClick={() => { onChange(next); setSay(""); }}>Apply to this occurrence</button>
    </div>
    {message && <p role="status">{message}</p>}
    {saved.map((p, i) => <button type="button" key={i} className="button compact secondary"
      onClick={() => onChange(saved.filter((_, n) => n !== i))}>{p.anchor} (#{p.occurrence}) → {p.say} ×</button>)}
  </details>;
}
