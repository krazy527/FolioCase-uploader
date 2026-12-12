"use client";

import Link from "next/link";
import { AppShell } from "@/components/app-shell";
import { Loading, Notice, PageHeader, StatusPill, useApi } from "@/components/ui";

type DashboardData = {
  workflows: { state: string; detail?: string; runs?: Record<string, Run | null> };
  drive: { state: string; detail?: string; data?: { bufferCount: number; history: unknown; assets: AssetHealth } };
  elevenLabs: { state: string; data?: Record<string, unknown> };
  pollinations: { state: string; data?: Record<string, unknown> };
};
type Run = { name: string; status: string; conclusion: string | null; html_url: string; created_at: string; updated_at: string; head_sha: string; head_commit?: { message?: string }; run_number: number; failureSummary?: string };
type AssetHealth = { expectedBgm: number; presentBgm: number; missingBgm: string[]; unexpectedBgm: string[]; sfxCount: number };

const workflowNames: Record<string, string> = {
  "m1_write_buffer.yml": "M1 · Write buffer",
  "m2_render_upload.yml": "M2 · Render & upload",
  "m3_autonomous_loop.yml": "M3 · Analytics & queue",
  "editorial_pilots.yml": "Editorial pilots",
  "narrator_preview.yml": "Narrator preview",
};

function duration(run: Run) {
  const ms = new Date(run.updated_at).getTime() - new Date(run.created_at).getTime();
  if (!Number.isFinite(ms) || ms < 0) return "—";
  return ms < 60_000 ? `${Math.round(ms / 1000)} sec` : `${Math.floor(ms / 60_000)}m ${Math.round((ms % 60_000) / 1000)}s`;
}

function historySummary(raw: unknown) {
  if (Array.isArray(raw)) return raw;
  if (raw && typeof raw === "object") {
    const obj = raw as Record<string, unknown>;
    for (const key of ["episodes", "history", "uploads", "uploaded", "videos"]) if (Array.isArray(obj[key])) return obj[key] as unknown[];
  }
  return [];
}

export default function Dashboard() {
  const { data, error, loading, refresh } = useApi<DashboardData>("/api/dashboard", 60_000);
  const runs = data?.workflows.runs || {};
  const history = historySummary(data?.drive.data?.history);
  const latest = Object.entries(runs).filter(([, run]) => run).map(([key, run]) => ({ key, run: run! }));
  return <AppShell>
    <PageHeader eyebrow="PRIVATE PIPELINE · LIVE" title="Mission control" detail="Your documentary pipeline, health signals, and production queue at a glance."
      action={<button className="button secondary" onClick={() => void refresh()}>↻ Refresh</button>} />
    {error && <Notice tone="error">{error}</Notice>}
    <section className="stat-grid">
      <article className="stat-card"><span className="stat-icon">◷</span><div className="stat-label">Buffered episodes</div><strong>{loading ? "—" : data?.drive.data?.bufferCount ?? "—"}</strong><small>Waiting for editorial or production</small></article>
      <article className="stat-card"><span className="stat-icon">▣</span><div className="stat-label">Published episodes</div><strong>{loading ? "—" : history.length}</strong><small>From Drive history.json</small></article>
      <article className="stat-card"><span className="stat-icon">♫</span><div className="stat-label">BGM library</div><strong>{loading ? "—" : `${data?.drive.data?.assets.presentBgm ?? "—"} / ${data?.drive.data?.assets.expectedBgm ?? 42}`}</strong><small>Expected tracks available</small></article>
      <article className="stat-card"><span className="stat-icon">◎</span><div className="stat-label">Active workflows</div><strong>{latest.filter(({ run }) => run.status === "in_progress" || run.status === "queued").length}</strong><small>Currently running on GitHub Actions</small></article>
    </section>

    <section className="section-block">
      <div className="section-heading"><div><div className="eyebrow">PIPELINE</div><h2>Workflow status</h2></div><Link href="/commands" className="text-link">Open runner ↗</Link></div>
      {loading ? <Loading rows={5} /> : data?.workflows.state !== "ok" ? <Notice tone="error">GitHub workflow status unavailable: {data?.workflows.detail || "Check the GitHub token and Actions permissions."}</Notice> :
        <div className="run-list">{Object.entries(workflowNames).map(([key, label]) => {
          const run = runs[key];
          return <div className="run-row" key={key}>
            <div className="run-dot">{key.startsWith("m") ? key.slice(1, 2) : "✦"}</div>
            <div className="run-main"><b>{label}</b><small>{run ? `${run.name} · #${run.run_number}` : "No runs recorded yet"}</small></div>
            {run && <><StatusPill status={run.status === "completed" ? run.conclusion || "completed" : run.status} /><span className="run-duration">{duration(run)}</span><span className="run-commit">{run.head_sha.slice(0, 7)}</span><a className="icon-link" target="_blank" rel="noreferrer" href={run.html_url}>↗</a>{run.failureSummary && <div className="failure-summary">{run.failureSummary}</div>}</>}
          </div>;
        })}</div>}
    </section>

    <section className="two-column section-block">
      <div className="panel">
        <div className="section-heading"><div><div className="eyebrow">CONNECTED SERVICES</div><h2>API & quota health</h2></div></div>
        <HealthRow name="Google Drive" state={data?.drive.state} detail={data?.drive.state === "ok" ? "Connected · state & asset folders readable" : data?.drive.detail || "Checking connection"} />
        <HealthRow name="ElevenLabs" state={data?.elevenLabs.state} detail={quotaDetail(data?.elevenLabs.data, data?.elevenLabs.state)} />
        <HealthRow name="Pollinations" state={data?.pollinations.state} detail={quotaDetail(data?.pollinations.data, data?.pollinations.state)} />
      </div>
      <div className="panel">
        <div className="section-heading"><div><div className="eyebrow">DRIVE ASSETS</div><h2>Library check</h2></div><Link href="/assets" className="text-link">Manage ↗</Link></div>
        {loading ? <Loading rows={2} /> : data?.drive.data ? <>
          <div className="asset-line"><span>BGM tracks</span><b>{data.drive.data.assets.presentBgm} / {data.drive.data.assets.expectedBgm}</b></div>
          <div className="meter"><i style={{ width: `${data.drive.data.assets.expectedBgm ? data.drive.data.assets.presentBgm / data.drive.data.assets.expectedBgm * 100 : 0}%` }} /></div>
          <p className="muted small">{data.drive.data.assets.missingBgm.length ? `${data.drive.data.assets.missingBgm.length} missing · ${data.drive.data.assets.sfxCount} SFX files` : `All expected tracks found · ${data.drive.data.assets.sfxCount} SFX files`}</p>
          {(data.drive.data.assets.missingBgm.length > 0 || data.drive.data.assets.unexpectedBgm.length > 0) && <div className="missing-list">
            {data.drive.data.assets.missingBgm.slice(0, 3).map((name) => <span key={name}>Missing · {name}</span>)}
            {data.drive.data.assets.unexpectedBgm.slice(0, 3).map((name) => <span key={name}>Unexpected · {name}</span>)}
          </div>}
        </> : <Notice>Drive library health will appear when Google Drive is connected.</Notice>}
      </div>
    </section>

    <section className="section-block">
      <div className="section-heading"><div><div className="eyebrow">CHANNEL</div><h2>Recent uploads</h2></div><span className="muted small">Live from Drive history.json</span></div>
      {loading ? <Loading rows={3} /> : history.length ? <div className="history-table">
        <div className="history-head"><span>Episode</span><span>Published / scheduled</span><span>Views</span><span>Likes</span><span>Comments</span><span>Retention</span></div>
        {history.slice(-5).reverse().map((entry, index) => {
          const row = entry as Record<string, unknown>;
          const stats = row.stats && typeof row.stats === "object" ? row.stats as Record<string, unknown> : {};
          const analytics = data?.drive.data?.history && typeof data.drive.data.history === "object"
            ? (data.drive.data.history as Record<string, unknown>).youtube_analytics as Record<string, unknown> | undefined : undefined;
          const videoId = typeof row.youtube_video_id === "string" ? row.youtube_video_id : "";
          const videoAnalytics = analytics?.videos && typeof analytics.videos === "object"
            ? (analytics.videos as Record<string, Record<string, unknown>>)[videoId] : undefined;
          const watch = videoAnalytics?.watch_time as Record<string, unknown> | undefined;
          const retention = watch?.averageViewPercentage;
          return <div className="history-row" key={`${String(row.video_id || row.episode_id || index)}`}>
            <b>{String(row.title || row.book_title || row.episode_id || `Episode ${history.length - index}`)}</b>
            <span>{String(row.publish_at || row.published_at || row.scheduled_at || "—")}</span>
            <span>{String(row.views ?? stats.views ?? "—")}</span><span>{String(row.likes ?? stats.likes ?? "—")}</span><span>{String(row.comments ?? stats.comments ?? "—")}</span>
            <span>{retention !== undefined ? `${Number(retention).toFixed(1)}%` : "—"}</span>
          </div>;
        })}
      </div> : <div className="empty-state">No episode history is available yet. Run M0 to initialize Drive state.</div>}
    </section>
  </AppShell>;
}

function quotaDetail(data?: Record<string, unknown>, state?: string) {
  if (state === "not_configured") return "Optional API key not configured";
  if (state !== "ok" || !data) return state === "unavailable" ? "Provider not reachable" : "Checking balance";
  const used = data.character_count ?? data.character_count_used ?? data.credits_used ?? data.balance;
  const total = data.character_limit ?? data.character_count_limit ?? data.credits ?? data.limit;
  const tier = data.tier ?? data.plan ?? data.subscription_tier;
  return [used !== undefined && total !== undefined ? `${used} / ${total} credits` : "Connected", tier ? `· ${String(tier)}` : ""].join(" ");
}

function HealthRow({ name, state, detail }: { name: string; state?: string; detail: string }) {
  return <div className="health-row"><span className={`health-dot ${state === "ok" ? "good" : state === "not_configured" ? "neutral" : "warn"}`} /><div><b>{name}</b><small>{detail}</small></div><StatusPill status={state || "loading"} /></div>;
}
