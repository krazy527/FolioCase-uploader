"use client";

import { useEffect, useState } from "react";
import { Loading, Notice, postJson, StatusPill, useApi } from "@/components/ui";
import { workflows } from "@/lib/workflows";
import { formatDate } from "@/lib/format-date";

type Run = { id: number; name: string; status: string; conclusion?: string; html_url: string; created_at: string; event: string; run_attempt: number; head_branch: string };
type Job = { id: number; name: string; status: string; conclusion?: string; html_url: string; steps?: Array<{ number: number; name: string; status: string; conclusion?: string }> };
type History = { runs: Run[]; total: number; workflow: { state: string; html_url: string } };

export function ActionsHistory() {
  const [workflow, setWorkflow] = useState("m2_render_upload.yml");
  const [days, setDays] = useState("2");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [runId, setRunId] = useState("");
  const [pending, setPending] = useState<{ action: string; label: string }>();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ failed: boolean; text: string }>();
  const search = new URLSearchParams({ workflow, days, status, page: String(page) });
  const history = useApi<History>(`/api/actions?${search}`, 30_000);
  const detail = useApi<{ run: Run; jobs: Job[] }>(runId ? `/api/actions?run=${runId}` : "", 20_000);
  const refreshHistory = history.refresh;
  useEffect(() => {
    window.addEventListener("workflow-dispatched", refreshHistory);
    return () => window.removeEventListener("workflow-dispatched", refreshHistory);
  }, [refreshHistory]);
  const info = history.data?.workflow;
  const current = detail.data?.run;
  const healthy = info?.state === "active";
  const canCancel = current && ["queued", "in_progress", "waiting", "requested", "pending"].includes(current.status);
  const canRetry = current?.status === "completed" && ["failure", "timed_out"].includes(current.conclusion || "");

  function clearSelection() { setRunId(""); setPending(undefined); setMessage(undefined); setPage(1); }
  async function runAction() {
    if (!pending) return;
    setBusy(true);
    try {
      await postJson("/api/actions", { action: pending.action, workflow, id: runId });
      setMessage({ failed: false, text: "GitHub accepted the request." });
      setPending(undefined);
      await Promise.all([history.refresh(), detail.refresh()]);
    } catch (cause) {
      setMessage({ failed: true, text: cause instanceof Error ? cause.message : "GitHub request failed." });
    } finally { setBusy(false); }
  }

  return <section className="section-block">
    <div className="section-heading"><h2>Actions history</h2><button className="button secondary compact" onClick={() => { void history.refresh(); void detail.refresh(); }}>Refresh runs</button></div>
    <div className="portal-filter">
      <label className="field-label">Workflow<select value={workflow} onChange={(e) => { setWorkflow(e.target.value); clearSelection(); }}>
        {Object.entries(workflows).map(([name, config]) => <option key={name} value={name}>{config.label}</option>)}</select></label>
      <label className="field-label">Date range<select value={days} onChange={(e) => { setDays(e.target.value); clearSelection(); }}>
        <option value="2">Last 2 days</option><option value="7">Last 7 days</option><option value="30">Last 30 days</option><option value="90">Last 90 days</option><option value="0">All runs</option></select></label>
      <label className="field-label">Status<select value={status} onChange={(e) => { setStatus(e.target.value); clearSelection(); }}>
        <option value="">Any status</option><option value="in_progress">In progress</option><option value="queued">Queued</option><option value="success">Succeeded</option><option value="failure">Failed</option><option value="cancelled">Cancelled</option></select></label>
    </div>
    {message && <Notice tone={message.failed ? "error" : "success"}>{message.text}</Notice>}
    {info && <div className="portal-workflow-state"><StatusPill status={info.state} /><a href={info.html_url} className="text-link" target="_blank" rel="noreferrer">Workflow on GitHub ↗</a>
      <button className="button secondary compact" disabled={busy} onClick={() => setPending({ action: healthy ? "disable" : "enable", label: healthy ? "Disable this workflow" : "Enable this workflow" })}>{healthy ? "Disable" : "Enable"}</button></div>}
    {pending && <div className="portal-confirm"><strong>{pending.label}?</strong><button className="button secondary compact" disabled={busy} onClick={() => setPending(undefined)}>Back</button><button className="button primary compact" disabled={busy} onClick={() => void runAction()}>{busy ? "Sending…" : "Confirm"}</button></div>}
    <div className="portal-library">
      <div>{history.loading ? <Loading /> : history.error ? <Notice tone="error">{history.error}</Notice> : history.data && <>
        <div className="run-list">{history.data.runs.length ? history.data.runs.map((run) => <button type="button" className="run-row episode-list-button" aria-pressed={runId === String(run.id)} key={run.id} onClick={() => { setRunId(String(run.id)); setPending(undefined); setMessage(undefined); }}>
          <span className="run-main"><b>{run.name}</b><small>{run.event} · {formatDate(run.created_at)}</small></span>
          <StatusPill status={run.conclusion || run.status} />
        </button>) : <div className="empty-state">No workflow runs in this view.</div>}</div>
        <div className="portal-pagination"><small>{history.data.total} runs</small><button className="button secondary compact" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page}</span><button className="button secondary compact" disabled={page >= 50 || page * 20 >= history.data.total} onClick={() => setPage(page + 1)}>Next</button></div>
      </>}</div>
      {detail.loading ? <Loading /> : detail.error ? <Notice tone="error">{detail.error}</Notice> : current ? <article className="panel episode-detail">
        <div className="section-heading"><div><h2>{current.name}</h2><small className="muted">#{current.id} · attempt {current.run_attempt} · {current.head_branch}</small></div><StatusPill status={current.conclusion || current.status} /></div>
        <div className="toolbar-actions">
          <a className="button secondary compact" href={current.html_url} target="_blank" rel="noreferrer">Logs & artifacts ↗</a>
          {canCancel && <button className="button secondary compact" disabled={busy} onClick={() => setPending({ action: "cancel", label: "Cancel this active run" })}>Cancel run</button>}
          {canRetry && <button className="button secondary compact" disabled={busy} onClick={() => setPending({ action: "rerunFailed", label: "Retry failed jobs in this run" })}>Retry failed jobs</button>}
        </div>
        {detail.data?.jobs.map((job) => <details className="action-job" key={job.id} open={job.conclusion === "failure"}>
          <summary><b>{job.name}</b><StatusPill status={job.conclusion || job.status} /></summary>
          {job.steps?.map((step) => <div className="action-step" key={step.number}><span>{step.name}</span><StatusPill status={step.conclusion || step.status} /></div>)}
          <a className="text-link" href={job.html_url} target="_blank" rel="noreferrer">Job log ↗</a>
        </details>)}
      </article> : <div className="panel empty-state tall">Select a run to inspect its jobs and steps.</div>}
    </div>
  </section>;
}
