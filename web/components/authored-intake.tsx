"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { type AuthoredDraft, type AuthoredScene } from "@/lib/authored-queue";
import { presets, type ChannelProfile } from "@/lib/channel-profile";
import { Notice, postJson, useApi } from "@/components/ui";

const newScene = (): AuthoredScene => ({ chapter: "", narration: "", visual_prompt: "" });
const newDraft = (preset: string): AuthoredDraft => ({ preset, title: "", author: "", category: "",
  rights_reference: "", editorial_notes: "", scenes: [newScene(), newScene()] });

export function AuthoredIntake({ onSave }: { onSave: () => Promise<void> }) {
  const channel = useApi<{ profile: ChannelProfile }>("/api/channel");
  const fallback = channel.data?.profile?.content.preset;
  const [edit, setEdit] = useState<AuthoredDraft | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ id?: string; error?: string }>();
  const draft = edit ?? newDraft(fallback && fallback !== "book_narration" ? fallback : "original_story");
  const field = (name: keyof Omit<AuthoredDraft, "scenes">, value: string) => setEdit({ ...draft, [name]: value });
  function updateScene(index: number, key: keyof AuthoredScene, value: string) {
    setEdit({ ...draft, scenes: draft.scenes.map((scene, i) => i === index ? { ...scene, [key]: value } : scene) });
  }
  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setResult(undefined);
    try {
      const reply = await postJson("/api/authored", draft);
      setResult({ id: reply.episodeId });
      setEdit(null);
      await onSave();
    } catch (error) {
      setResult({ error: error instanceof Error ? error.message : "Could not save episode." });
    } finally { setBusy(false); }
  }
  return <details className="panel authored-panel">
    <summary>Add an authored episode</summary>
    <form className="form-panel" onSubmit={save}>
      <p className="muted">Supply the final narration and visual direction for each scene. You can prepare a private M1 trial before sending it through production.</p>
      {result?.error && <Notice tone="error">{result.error}</Notice>}
      {result?.id && <Notice tone="success">{result.id} was queued. <Link href="/commands">Open Actions</Link></Notice>}
      <div className="portal-fields">
        <label className="field-label" htmlFor="authored-format">Format<select id="authored-format" aria-label="Format" value={draft.preset} onChange={(e) => field("preset", e.target.value)}>
          {Object.entries(presets).filter(([key]) => key !== "book_narration").map(([key, title]) => <option key={key} value={key}>{title}</option>)}
        </select></label>
        <label className="field-label">Episode title<input value={draft.title} required maxLength={160} onChange={(e) => field("title", e.target.value)} /></label>
        <label className="field-label">Creator credit<input value={draft.author} required maxLength={120} onChange={(e) => field("author", e.target.value)} /></label>
        <label className="field-label">Category<input value={draft.category} required maxLength={60} onChange={(e) => field("category", e.target.value)} /></label>
      </div>
      {draft.preset === "kids_story" && channel.data?.profile?.content.made_for_kids !== true &&
        <Notice>Set the Made for Kids audience in <Link href="/channel">Channel settings</Link> before adding this episode.</Notice>}
      <label className="field-label">Rights reference<input required value={draft.rights_reference} maxLength={1000} onChange={(e) => field("rights_reference", e.target.value)} placeholder="Original work, license, or clearance reference" /></label>
      <label className="field-label">Episode description<textarea value={draft.editorial_notes} rows={2} maxLength={2000} onChange={(e) => field("editorial_notes", e.target.value)} /></label>
      {draft.scenes.map((scene, index) => <fieldset key={index} className="authored-scene">
        <legend>Scene {index + 1}</legend>
        <label className="field-label">{draft.preset === "poetry" ? "Stanza or chapter" : "Chapter"}<input value={scene.chapter} required maxLength={50} onChange={(e) => updateScene(index, "chapter", e.target.value)} /></label>
        <label className="field-label">Spoken text<textarea value={scene.narration} required rows={4} maxLength={4000} onChange={(e) => updateScene(index, "narration", e.target.value)} /></label>
        <label className="field-label">Visual direction<textarea value={scene.visual_prompt} required rows={2} maxLength={600} onChange={(e) => updateScene(index, "visual_prompt", e.target.value)} /></label>
        {draft.scenes.length > 2 && <button type="button" className="button secondary compact" onClick={() => setEdit({ ...draft, scenes: draft.scenes.filter((_, i) => i !== index) })}>Remove scene</button>}
      </fieldset>)}
      <div className="toolbar-actions"><button type="button" className="button secondary" disabled={draft.scenes.length >= 24} onClick={() => setEdit({ ...draft, scenes: [...draft.scenes, newScene()] })}>Add scene</button>
        <button className="button primary" disabled={busy}>{busy ? "Saving…" : "Add episode to queue"}</button></div>
    </form>
  </details>;
}
