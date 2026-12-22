"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export function PageHeader({ eyebrow, title, detail, action }: { eyebrow: string; title: string; detail: string; action?: React.ReactNode }) {
  return <div className="page-header"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{detail}</p></div>{action}</div>;
}

export function Loading({ rows = 4 }: { rows?: number }) {
  return <div className="skeleton-list">{Array.from({ length: rows }, (_, i) => <div className="skeleton" key={i} />)}</div>;
}

export function Notice({ children, tone = "info" }: { children: React.ReactNode; tone?: "info" | "error" | "success" }) {
  return <div className={`notice ${tone}`}>{children}</div>;
}

export function useApi<T>(url: string, refreshMs?: number) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const hasLoaded = useRef(false);
  const generation = useRef(0);
  const invalidate = useCallback(() => { ++generation.current; }, []);
  const lastUrl = useRef(url);
  const refresh = useCallback(async () => {
    const requestGeneration = ++generation.current;
    if (!url) {
      setLoading(false);
      return;
    }
    if (!hasLoaded.current) setLoading(true);
    try {
      const response = await fetch(url, { cache: "no-store" });
      const json = await response.json();
      if (requestGeneration !== generation.current) return;
      if (!response.ok) throw new Error(json.error || `Request failed (${response.status})`);
      setData(json);
      setError("");
      hasLoaded.current = true;
    } catch (cause) {
      if (requestGeneration !== generation.current) return;
      setError(cause instanceof Error ? cause.message : "Request failed");
      hasLoaded.current = true;
    } finally {
      if (requestGeneration === generation.current) setLoading(false);
    }
  }, [url]);
  useEffect(() => {
    hasLoaded.current = false;
    setData(null);
    setError("");
    lastUrl.current = url;
    void refresh();
    const timer = refreshMs ? window.setInterval(() => void refresh(), refreshMs) : undefined;
    return () => { invalidate(); if (timer) window.clearInterval(timer); };
  }, [refresh, refreshMs, url, invalidate]);
  const changingUrl = lastUrl.current !== url;
  return { data: changingUrl ? null : data, error: changingUrl ? "" : error, loading: changingUrl ? Boolean(url) : loading, refresh, setData };
}

export async function postJson(url: string, payload: unknown) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `Request failed (${response.status})`);
  return data;
}

export function StatusPill({ status }: { status?: string }) {
  const value = status || "unknown";
  return <span className={`status-pill status-${value.replaceAll("_", "-")}`}>{value.replaceAll("_", " ")}</span>;
}

export type TabItem = { id: string; label: string; badge?: string | number };

/**
 * Tab state that survives a reload through the URL hash (#tab-<id>). The first render always uses the
 * fallback so server and client markup match; the hash is applied after mount.
 */
export function useTabs(items: TabItem[], fallback = items[0]?.id ?? "", prefix = "tab") {
  const [active, setActive] = useState(fallback);
  const ids = items.map((item) => item.id).join("|");
  useEffect(() => {
    const fromHash = window.location.hash.replace(`#${prefix}-`, "");
    if (ids.split("|").includes(fromHash)) setActive(fromHash);
  }, [ids, prefix]);
  const select = useCallback((id: string) => {
    setActive(id);
    window.history.replaceState(null, "", `#${prefix}-${id}`);
  }, [prefix]);
  return { active: items.some((item) => item.id === active) ? active : fallback, select, prefix };
}

export function TabList({ items, tabs, label }: { items: TabItem[]; tabs: ReturnType<typeof useTabs>; label: string }) {
  function move(event: React.KeyboardEvent<HTMLButtonElement>, index: number) {
    const offset = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    if (!offset) return;
    event.preventDefault();
    const next = items[(index + offset + items.length) % items.length];
    tabs.select(next.id);
    document.getElementById(`${tabs.prefix}-button-${next.id}`)?.focus();
  }
  return <div className="tab-list" role="tablist" aria-label={label}>
    {items.map((item, index) => <button key={item.id} type="button" role="tab" id={`${tabs.prefix}-button-${item.id}`}
      aria-selected={tabs.active === item.id} aria-controls={`${tabs.prefix}-panel-${item.id}`}
      tabIndex={tabs.active === item.id ? 0 : -1} className="tab-button"
      onClick={() => tabs.select(item.id)} onKeyDown={(event) => move(event, index)}>
      {item.label}{item.badge !== undefined && item.badge !== "" && <span className="tab-badge">{item.badge}</span>}
    </button>)}
  </div>;
}

/** Inactive panels stay mounted (hidden) so unsaved form input survives switching tabs. */
export function TabPanel({ id, tabs, children, className = "" }: { id: string; tabs: ReturnType<typeof useTabs>;
  children: React.ReactNode; className?: string }) {
  return <div role="tabpanel" id={`${tabs.prefix}-panel-${id}`} aria-labelledby={`${tabs.prefix}-button-${id}`}
    data-tab={id} hidden={tabs.active !== id} className={`tab-panel ${className}`}>{children}</div>;
}
