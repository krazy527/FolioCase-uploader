"use client";

import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { AppShell } from "@/components/app-shell";
import { Notice, PageHeader, postJson } from "@/components/ui";
import { NarratorRunForm } from "@/components/narrator-run-form";
import { PipelineRunForm } from "@/components/pipeline-run-form";
import { ActionsHistory } from "@/components/actions-history";

const sentenceCase = (key: string) => { const words = key.replaceAll("_", " ").replace(/\bid\b/g, "ID"); return words.charAt(0).toUpperCase() + words.slice(1); };

type Field = { key: string; value: string; options?: string[] };

const workflows = [
  { file: "m3_autonomous_loop.yml", title: "M3 · Analytics & queue", description: "Sync YouTube analytics and replenish the book queue.", fields: [] },
  { file: "m0_init.yml", title: "M0 · Initialize Drive", description: "Create FolioCase Drive state folders and safe defaults.", fields: [] },
  { file: "queue_migration.yml", title: "Queue · Move content out of books.json",
    description: "One-time cleanup: keep each episode's scenes and Story Bible in state/submissions. Run check first, then move (a books.json backup is saved first).",
    fields: [{ key: "mode", value: "check", options: ["check", "move"] }] },
  { file: "editorial_pilots.yml", title: "Editorial pilots", description: "Draft, preview, or compare an editorial pilot.", fields: [
    { key: "action", value: "draft", options: ["draft", "preview", "compare"] },
    { key: "pilot", value: "book_idea", options: ["book_idea", "original_mystery"] },
    { key: "pilot_video_id", value: "" }, { key: "baseline_video_id", value: "" }, { key: "observation", value: "" },
    { key: "decision", value: "none", options: ["none", "repeat", "revise", "retire"] },
  ] },
];

function DraftRunForm() {
  const episode = useSearchParams().get("m1_episode") || "";
  return <PipelineRunForm key={episode} stage="m1" initialEpisode={episode} />;
}

export default function CommandsPage() {
  const [values, setValues] = useState<Record<string, Record<string, string>>>({});
  const [busy, setBusy] = useState("");
  const [notice, setNotice] = useState("");
  const [failure, setFailure] = useState(false);

  function getValue(file: string, field: Field) {
    return values[file]?.[field.key] ?? field.value;
  }
  function update(file: string, key: string, value: string) {
    setValues((current) => ({ ...current, [file]: { ...current[file], [key]: value } }));
  }
  async function trigger(file: string) {
    setBusy(file); setNotice(""); setFailure(false);
    try {
      const flow = workflows.find((workflow) => workflow.file === file);
      if (!flow) return;
      const inputs = Object.fromEntries(flow.fields.map((field) => [field.key, getValue(file, field)]));
      await postJson("/api/workflows", { workflow: file, inputs });
      setNotice(`${flow.title} dispatched to GitHub Actions.`);
      window.dispatchEvent(new Event("workflow-dispatched"));
    } catch (cause) {
      setFailure(true); setNotice(cause instanceof Error ? cause.message : "Workflow dispatch failed");
    } finally { setBusy(""); }
  }

  return <AppShell>
    <PageHeader eyebrow="ACTIONS · LIVE TRACKER" title="Workflow runner" detail="Start pipeline jobs and monitor active GitHub Actions steps." />
    {notice && <Notice tone={failure ? "error" : "success"}>{notice}</Notice>}
    <section className="section-block">
      <div className="section-heading"><div><div className="eyebrow">RUN CONTROL</div><h2>Dispatch a workflow</h2></div></div>
      <div className="portal-grid">
        <Suspense fallback={<p>Loading M1…</p>}><DraftRunForm /></Suspense>
        <PipelineRunForm stage="m2" />
      </div>
      <details className="section-block">
      <summary>Maintenance and pilot workflows</summary>
      <div className="command-grid">{workflows.map((flow) => <article className="command-card panel" key={flow.file}>
        <div className="command-title"><span className="command-mark">{flow.file.startsWith("m") ? flow.file.slice(1, 2) : "✦"}</span><div><h3>{flow.title}</h3><p>{flow.description}</p></div></div>
        <div className="command-fields">{flow.fields.map((field) => <label key={field.key} className="field-label">{sentenceCase(field.key)}
          {field.options ? <select value={getValue(flow.file, field)} onChange={(event) => update(flow.file, field.key, event.target.value)}>{field.options.map((option) => <option key={option} value={option}>{option}</option>)}</select> :
            <input value={getValue(flow.file, field)} onChange={(event) => update(flow.file, field.key, event.target.value)} placeholder="Optional" />}
        </label>)}</div>
        <button className="button primary full" disabled={busy !== ""} onClick={() => void trigger(flow.file)}>{busy === flow.file ? "Dispatching…" : "Run workflow ↗"}</button>
      </article>)}<NarratorRunForm /></div>
      </details>
    </section>
    <ActionsHistory />
  </AppShell>;
}
