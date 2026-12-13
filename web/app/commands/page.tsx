"use client";

import { useState } from "react";
import { AppShell } from "@/components/app-shell";
import { Loading, Notice, PageHeader, postJson, StatusPill, useApi } from "@/components/ui";

type Job = { name: string; status: string; conclusion: string | null; steps?: Array<{ name: string; status: string; conclusion: string | null }> };
type Run = { id: number; name: string; status: string; conclusion: string | null; html_url: string; created_at: string; head_sha: string; jobs?: Job[] };
type Runs = Record<string, Run[]>;
type Field = { key: string; value: string | boolean; options?: string[]; bool?: boolean };

const workflows = [
  { file: "m1_write_buffer.yml", title: "M1 · Write buffer", description: "Draft a production episode or a private trial, or refresh saved visuals.", fields: [
    { key: "mode", value: "prod", options: ["prod", "trial"] }, { key: "trial_episode", value: "" },
    { key: "review_episode", value: "" },
    { key: "editorial_review", value: "report", options: ["report", "revise", "enforce"] },
    { key: "refresh_episode", value: "" }, { key: "refresh_scene", value: "" }, { key: "selection_only", value: false, bool: true },
    { key: "refresh_asset", value: "all", options: ["all", "thumbnail", "short_1", "short_2", "short_3"] },
    { key: "cloudflare_check", value: "off", options: ["off", "access", "samples"] },
  ] },
  { file: "m2_render_upload.yml", title: "M2 · Render & upload", description: "Render a trial to Drive or run the YouTube production flow.", fields: [
    { key: "mode", value: "prod", options: ["prod", "trial"] }, { key: "trial_episode", value: "" },
    { key: "trial_art", value: "reuse", options: ["reuse", "klein", "schnell", "dev", "cards"] },
    { key: "voice_provider", value: "auto", options: ["auto", "edge-tts", "hf-parallel", "hf-indic-parler"] },
    { key: "narrator_avatar", value: "auto", options: ["auto", "male", "female", "off"] },
    { key: "hf_voice_only_episode", value: "" }, { key: "approve_preview", value: "" },
    { key: "retry_captions_episode", value: "" },
  ] },
  { file: "m3_autonomous_loop.yml", title: "M3 · Analytics & queue", description: "Sync YouTube analytics and replenish the book queue.", fields: [] },
  { file: "m0_init.yml", title: "M0 · Initialize Drive", description: "Create FolioCase Drive state folders and safe defaults.", fields: [] },
  { file: "editorial_pilots.yml", title: "Editorial pilots", description: "Draft, preview, or compare an editorial pilot.", fields: [
    { key: "action", value: "draft", options: ["draft", "preview", "compare"] },
    { key: "pilot", value: "book_idea", options: ["book_idea", "original_mystery"] },
    { key: "pilot_video_id", value: "" }, { key: "baseline_video_id", value: "" }, { key: "observation", value: "" },
    { key: "decision", value: "none", options: ["none", "repeat", "revise", "retire"] },
  ] },
  { file: "narrator_preview.yml", title: "Narrator preview", description: "Render an avatar preview, optionally using an existing Drive voice track.", fields: [
    { key: "audio_file_id", value: "" }, { key: "avatar", value: "both", options: ["both", "male", "female"] },
    { key: "side", value: "right", options: ["right", "left"] },
  ] },
];

export default function CommandsPage() {
  const { data, error, loading, refresh } = useApi<Runs>("/api/workflows", 30_000);
  const [values, setValues] = useState<Record<string, Record<string, string | boolean>>>({});
  const [busy, setBusy] = useState("");
  const [notice, setNotice] = useState("");
  const [failure, setFailure] = useState(false);

  function getValue(file: string, field: Field) {
    return values[file]?.[field.key] ?? field.value;
  }
  function update(file: string, key: string, value: string | boolean) {
    setValues((current) => ({ ...current, [file]: { ...current[file], [key]: value } }));
  }
  async function trigger(file: string) {
    setBusy(file); setNotice(""); setFailure(false);
    try {
      const response = await fetch("/api/workflows", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ workflow: file, inputs: Object.fromEntries(
          (workflows.find((flow) => flow.file === file)?.fields || []).map((field) => [field.key, getValue(file, field)]),
        ) }),
      });
      const body = await response.json();
      if (!response.ok) throw new Error(body.error || `Dispatch failed (${response.status})`);
      setNotice(`${workflows.find((flow) => flow.file === file)?.title} dispatched to GitHub Actions.`);
      void refresh();
    } catch (cause) {
      setFailure(true); setNotice(cause instanceof Error ? cause.message : "Workflow dispatch failed");
    } finally { setBusy(""); }
  }

  return <AppShell>
    <PageHeader eyebrow="ACTIONS · LIVE TRACKER" title="Workflow runner" detail="Start pipeline jobs and monitor active GitHub Actions steps." />
    {notice && <Notice tone={failure ? "error" : "success"}>{notice}</Notice>}
    <section className="section-block">
      <div className="section-heading"><div><div className="eyebrow">RUN CONTROL</div><h2>Dispatch a workflow</h2></div></div>
      <div className="command-grid">{workflows.map((flow) => <article className="command-card panel" key={flow.file}>
        <div className="command-title"><span className="command-mark">{flow.file.startsWith("m") ? flow.file.slice(1, 2) : "✦"}</span><div><h3>{flow.title}</h3><p>{flow.description}</p></div></div>
        <div className="command-fields">{flow.fields.map((field) => <label key={field.key} className="field-label">{field.key.replaceAll("_", " ")}
          {field.bool ? <span className="check-field"><input type="checkbox" checked={Boolean(getValue(flow.file, field))} onChange={(event) => update(flow.file, field.key, event.target.checked)} /> Selection-only preview</span> :
            field.options ? <select value={String(getValue(flow.file, field))} onChange={(event) => update(flow.file, field.key, event.target.value)}>{field.options.map((option) => <option key={option} value={option}>{option}</option>)}</select> :
              <input value={String(getValue(flow.file, field))} onChange={(event) => update(flow.file, field.key, event.target.value)} placeholder={field.key === "refresh_episode" ? "e.g. ep_book_001_p1" : "Optional"} />}
        </label>)}</div>
        <button className="button primary full" disabled={busy !== ""} onClick={() => void trigger(flow.file)}>{busy === flow.file ? "Dispatching…" : "Run workflow ↗"}</button>
      </article>)}</div>
    </section>
    <section className="section-block">
      <div className="section-heading"><div><div className="eyebrow">GITHUB ACTIONS</div><h2>Recent & active runs</h2></div><span className="live-tag"><i /> AUTO-REFRESH · 30 SEC</span></div>
      {loading ? <Loading rows={4} /> : error ? <Notice tone="error">{error}</Notice> : <div className="active-runs">
        {workflows.map((flow) => (data?.[flow.file] || []).map((run) => <article className="run-card panel" key={run.id}>
          <div className="run-card-heading"><div><h3>{run.name}</h3><small>{flow.title} · #{run.id} · {new Date(run.created_at).toLocaleString()}</small></div><StatusPill status={run.status === "completed" ? run.conclusion || "completed" : run.status} /><a className="text-link" href={run.html_url} target="_blank" rel="noreferrer">Open ↗</a></div>
          {run.jobs?.map((job) => <div className="job-row" key={job.name}>
            <StatusPill status={job.status === "completed" ? job.conclusion || "completed" : job.status} /><b>{job.name}</b>
            <div className="step-list">{job.steps?.map((step) => <span className={`step-chip ${step.conclusion || step.status}`} key={step.name}>{step.conclusion === "success" ? "✓" : step.status === "in_progress" ? "◌" : step.conclusion === "failure" ? "!" : "·"} {step.name}</span>)}</div>
          </div>)}
        </article>))}
        {!Object.values(data || {}).some((items) => items.length) && <div className="empty-state">No workflow runs yet. Dispatch a job above to get started.</div>}
      </div>}
    </section>
  </AppShell>;
}
