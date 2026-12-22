"use client";

import { useState } from "react";
import { AppShell } from "@/components/app-shell";
import { Loading, Notice, PageHeader, StatusPill, useApi } from "@/components/ui";
import type { UsageResponse, UsageMetric } from "@/lib/usage-types";
import { formatDate } from "@/lib/format-date";

function display(metric: UsageMetric) {
  return new Intl.NumberFormat(undefined, metric.unit === "USD"
    ? { style: "currency", currency: "USD", maximumFractionDigits: 4 }
    : { maximumFractionDigits: 2 }).format(metric.value);
}

export default function UsagePage() {
  const { data, error, loading, refresh } = useApi<UsageResponse>("/api/usage");
  const [refreshing, setRefreshing] = useState(false);
  async function reload() {
    setRefreshing(true);
    try { await refresh(); } finally { setRefreshing(false); }
  }
  return <AppShell>
    <PageHeader eyebrow="PROVIDERS · PRIVATE REPORTING" title="Usage & balance"
      detail="Reported balances, usage and clearly labelled allowance estimates. Every provider has its own reporting window and permissions."
      action={<button className="button secondary" disabled={loading || refreshing} onClick={() => void reload()}>{refreshing ? "Checking providers…" : "↻ Refresh balances"}</button>} />
    <Notice>Balance, token usage and quota are different. Estimates are not prepaid credits or guaranteed spendable allowance. Missing reports are shown as unavailable—not zero. No generation requests run when refreshing.</Notice>
    {error && <Notice tone="error">{error}</Notice>}
    {loading ? <Loading rows={6} /> : data && <>
      <p className="muted small">Last checked: {formatDate(data.fetchedAt, "datetime", "not yet")} · Refresh on demand; reports may lag.</p>
      <div className="provider-grid">{data.providers.map((provider) => <article className="panel provider-card" key={provider.id}>
        <div className="section-heading"><div><div className="eyebrow">{provider.period}</div><h2>{provider.name}</h2></div><StatusPill status={provider.state} /></div>
        {provider.metrics.length ? <dl className="provider-metrics">{provider.metrics.map((metric) => <div key={metric.label}>
          <dt>{metric.label}{metric.basis === "estimated" && <span className="estimate-tag">ESTIMATE</span>}</dt>
          <dd>{display(metric)}{metric.unit !== "USD" && <small> {metric.unit}</small>}</dd>
        </div>)}</dl> : <div className="empty-state">{provider.state === "not_configured" ? "Reporting credentials needed" : provider.state === "no_data" ? "No reporting data supplied" : "Report unavailable"}</div>}
        <p className={`provider-detail ${provider.state === "unavailable" ? "provider-error" : ""}`}>{provider.detail}</p>
        <details className="provider-setup"><summary>Server configuration</summary><ul>{provider.setup.map((name) => <li key={name}><code>{name}</code></li>)}</ul><p>Set these in Vercel Production environment variables and redeploy, or configure locally and restart. GitHub Actions secret values cannot be read back automatically.</p></details>
        <a className="text-link" href={provider.dashboardUrl} target="_blank" rel="noreferrer">Open provider dashboard ↗</a>
      </article>)}</div>
    </>}
  </AppShell>;
}
