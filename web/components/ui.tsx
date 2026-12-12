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
