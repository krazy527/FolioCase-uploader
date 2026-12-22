"use client";

import { useState } from "react";
import { Loading, Notice, useApi } from "@/components/ui";
import { restoredEpisode } from "@/lib/episode-history";

type Versions = { versions: { id: string; name: string }[] };
const when = (name: string) => {
  const match = /^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z/.exec(name);
  return match ? new Date(`${match[1]}-${match[2]}-${match[3]}T${match[4]}:${match[5]}:${match[6]}Z`).toLocaleString() : name;
};

/** Earlier saved versions of this script. Loading one stages it in the editor; Save edits makes it current. */
export function EpisodeHistoryPanel({ folderId, current, onLoad }: { folderId: string; current: Record<string, unknown>;
  onLoad: (episode: Record<string, unknown>, label: string) => void }) {
  const list = useApi<Versions>(`/api/drive?action=episodeHistory&id=${encodeURIComponent(folderId)}`);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  async function load(id: string, name: string) {
    setBusy(id); setError("");
    try {
      const response = await fetch(`/api/drive?action=episodeHistory&id=${encodeURIComponent(folderId)}&version=${encodeURIComponent(id)}`);
      const reply = await response.json();
      if (!response.ok) throw new Error(reply.error || "Could not read this version.");
      const episode = restoredEpisode(current, reply.snapshot);
      if (!episode) throw new Error("This version has a different set of scenes and cannot be restored here.");
      onLoad(episode, when(name));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not read this version.");
    } finally { setBusy(""); }
  }
  return <section className="panel form-panel">
    <div className="panel-heading"><div><h2>History</h2>
      <p>Each Buffer save keeps the version it replaced. Loading one puts its narration, visual prompts and sound plan in the
        editor; nothing changes in Drive until you choose Save edits.</p></div></div>
    {error && <Notice tone="error">{error}</Notice>}
    {list.loading ? <Loading rows={2} /> : list.error ? <Notice tone="error">{list.error}</Notice> :
      !list.data?.versions.length ? <div className="empty-state">No earlier versions yet. They appear after the first saved edit.</div> :
      <div className="queue-list">{list.data.versions.map((row) => <article className="queue-row panel" key={row.id}>
        <div className="queue-book"><b>Saved before {when(row.name)}</b><small>{row.name}</small></div>
        <div className="queue-actions"><button type="button" className="button secondary compact" disabled={!!busy}
          onClick={() => void load(row.id, row.name)}>{busy === row.id ? "Loading…" : "Load into editor"}</button></div>
      </article>)}</div>}
  </section>;
}
