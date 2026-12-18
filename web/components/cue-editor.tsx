"use client";

import { effects, spokenWords, type Cue, type Direction } from "@/lib/production-plan";

type Props = { narration: string; direction: Direction; onChange: (value: Direction) => void };

export function CueEditor({ narration, direction, onChange }: Props) {
  const words = spokenWords(narration);
  const choices = [...new Set(words.map((word) => word.anchor))];
  const { cues, protect, silent } = direction;
  function update(index: number, changes: Partial<Cue>) {
    onChange({ ...direction, cues: cues.map((cue, i) => i === index ? { ...cue, ...changes } : cue) });
  }
  return <fieldset className="authored-scene">
    <legend>Scene sounds · {silent ? "muted" : cues.length}</legend>
    <label><input type="checkbox" checked={silent} onChange={(event) => onChange({ ...direction, silent: event.target.checked })} /> Mute these effects</label>
    <p className="muted">Use a sentence’s first word for voices without word timing. The renderer skips uncertain matches. Protected words keep all their occurrences clear of these effects.</p>
    <label className="field-label">Protect a word
      <select value="" disabled={!choices.length || protect.length >= 12}
        onChange={(event) => onChange({ ...direction, protect: [...protect, event.target.value] })}>
        <option value="" disabled>Choose a word</option>
        {choices.filter((word) => !protect.includes(word)).map((word) => <option key={word}>{word}</option>)}
      </select>
    </label>
    <div className="toolbar-actions">{protect.map((word) => <button key={word} type="button" className="button compact secondary"
      onClick={() => onChange({ ...direction, protect: protect.filter((key) => key !== word) })}>
      {word}{!choices.includes(word) && " (missing)"} ×</button>)}</div>
    {cues.map((cue, i) => {
      const selected = words.findIndex((word) => word.anchor === cue.anchor && word.occurrence === cue.occurrence);
      return <div key={i} className="portal-fields">
        <label className="field-label">Effect {i + 1}<select value={cue.kind}
          onChange={(event) => update(i, { kind: event.target.value as Cue["kind"] })}>
          {Object.entries(effects).map(([key, title]) => <option key={key} value={key}>{title}</option>)}
        </select></label>
        <label className="field-label">On this word<select required value={selected < 0 ? "" : selected}
          onChange={(event) => update(i, words[Number(event.target.value)])}>
          <option disabled value="">Reselect the missing word</option>
          {words.map(({ anchor, occurrence }, index) => <option key={index} value={index}>{index + 1} · {anchor} (#{occurrence})</option>)}
        </select></label>
        <label className="field-label">Timing · {cue.offset_ms} ms<input type="range" min={-1000} max={1000} step={50}
          value={cue.offset_ms} onChange={(event) => update(i, { offset_ms: Number(event.target.value) })} /></label>
        <label className="field-label">Length · {cue.duration_ms} ms<input type="range" min={150} max={3000} step={50}
          value={cue.duration_ms} onChange={(event) => update(i, { duration_ms: Number(event.target.value) })} /></label>
        <label className="field-label">Effect level · {cue.gain_percent === 0 ? "muted" : (cue.gain_percent ?? 100) + "%"}
          <input type="range" min={0} max={100} step={5} value={cue.gain_percent ?? 100}
            onChange={(event) => update(i, { gain_percent: Number(event.target.value) })} /></label>
        <label><input type="checkbox" checked={!!cue.allow_trim}
          onChange={(event) => update(i, { allow_trim: event.target.checked })} /> Allow a shorter effect before protected words</label>
        <button type="button" className="button compact secondary"
          onClick={() => onChange({ ...direction, cues: cues.filter((_, n) => n !== i) })}>Remove effect</button>
      </div>;
    })}
    <button type="button" className="button compact secondary" disabled={!words.length || cues.length >= 12}
      onClick={() => onChange({ ...direction, cues: [...cues, { ...words[0], kind: "glass_clink", offset_ms: 0, duration_ms: 450 }] })}>
      Add effect</button>
  </fieldset>;
}
