"use client";

import { useState } from "react";
import Image from "next/image";
import { AppShell } from "@/components/app-shell";
import { Loading, Notice, PageHeader, StatusPill, useApi } from "@/components/ui";
import type { YouTubeOverview, YouTubeVideo } from "@/lib/youtube-types";
import { formatDate } from "@/lib/format-date";

function localTime(iso: string | null) {
  if (!iso) return "";
  const date = new Date(iso);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

function VideoForm({ video, onSaved, onClose }: { video: YouTubeVideo; onSaved: () => void; onClose: () => void }) {
  const [title, setTitle] = useState(video.title);
  const [description, setDescription] = useState(video.description);
  const [privacy, setPrivacy] = useState(video.privacy);
  const [publishAt, setPublishAt] = useState(localTime(video.publishAt));
  const [thumbnail, setThumbnail] = useState<File | null>(null);
  const [pending, setPending] = useState<"metadata" | "visibility" | "thumbnail" | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const locked = busy || pending !== null;

  async function confirm() {
    if (!pending) return;
    setBusy(true); setError("");
    try {
      let response: Response;
      if (pending === "thumbnail") {
        if (!thumbnail || thumbnail.size > 2 * 1024 * 1024) throw new Error("Select a JPEG or PNG up to 2 MB.");
        const form = new FormData();
        form.set("id", video.id); form.set("etag", video.etag); form.set("thumbnail", thumbnail);
        response = await fetch("/api/youtube", { method: "POST", body: form });
      } else {
        response = await fetch("/api/youtube", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({
          id: video.id, etag: video.etag, edit: pending,
          ...(pending === "metadata" ? { title, description } : { privacy, publishAt: publishAt ? new Date(publishAt).toISOString() : "" }),
        }) });
      }
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "YouTube update failed.");
      onSaved();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "YouTube update failed."); }
    finally { setBusy(false); setPending(null); }
  }

  return <section className="panel youtube-editor" aria-label="Edit YouTube video">
    <div className="section-heading"><div><div className="eyebrow">EDIT VIDEO · {video.id}</div><h2>{video.title}</h2></div><button className="button secondary compact" disabled={busy} onClick={onClose}>Close</button></div>
    {error && <Notice tone="error">{error} Your form is preserved; reload the video if it changed.</Notice>}
    <div className="two-column">
      <div className="youtube-fields">
        <h3>Title & description</h3>
        <label className="field-label">Title<input value={title} disabled={locked} maxLength={100} onChange={(event) => setTitle(event.target.value)} /></label>
        <label className="field-label">Description<textarea rows={8} value={description} disabled={locked} onChange={(event) => setDescription(event.target.value)} /></label>
        <small className="muted">Existing category, tags and language settings are preserved.</small>
        <button className="button secondary" disabled={locked || !title.trim()} onClick={() => setPending("metadata")}>Review metadata changes</button>
      </div>
      <div className="youtube-fields">
        <h3>Visibility & scheduling</h3>
        <label className="field-label">Visibility<select value={privacy} disabled={locked} onChange={(event) => { setPrivacy(event.target.value); if (event.target.value !== "private") setPublishAt(""); }}>
          <option value="private">Private</option><option value="unlisted">Unlisted</option><option value="public">Public</option>
        </select></label>
        <label className="field-label">Scheduled publish time · your local timezone<input type="datetime-local" value={publishAt} disabled={locked || privacy !== "private"} onChange={(event) => setPublishAt(event.target.value)} /></label>
        <small className="muted">Schedule only eligible private, never-published videos. Clear the time to remove an existing schedule. Public makes the video visible immediately.</small>
        <button className="button secondary" disabled={locked} onClick={() => setPending("visibility")}>Review visibility changes</button>
        <h3>Custom thumbnail</h3>
        <label className="field-label">JPEG or PNG · up to 2 MB<input type="file" accept="image/jpeg,image/png" disabled={locked} onChange={(event) => { setThumbnail(event.target.files?.[0] || null); setError(""); }} /></label>
        <button className="button secondary" disabled={locked || !thumbnail} onClick={() => setPending("thumbnail")}>Review thumbnail upload</button>
        <a className="text-link" target="_blank" rel="noreferrer" href={`https://studio.youtube.com/video/${video.id}/edit`}>Open this video in YouTube Studio ↗</a>
      </div>
    </div>
    {pending && <div className="notice youtube-confirm" role="alert">
      <b>Confirm changes to “{video.title}”</b>
      {pending === "metadata" ? <p>New title: {title}<br />Description: {description.length} characters. Only title and description will change.</p>
        : pending === "thumbnail" ? <p>Replace the current thumbnail with {thumbnail?.name}.</p>
        : <p>Visibility: {video.privacy} → {privacy}. {publishAt ? `Publish at ${new Date(publishAt).toLocaleString()} (${Intl.DateTimeFormat().resolvedOptions().timeZone}).` : video.publishAt ? "The existing schedule will be removed." : "No scheduled publish time."}</p>}
      <div className="toolbar-actions"><button className="button primary" disabled={busy} onClick={() => void confirm()}>{busy ? "Saving to YouTube…" : "Confirm & save to YouTube"}</button><button className="button secondary" disabled={busy} onClick={() => setPending(null)}>Cancel</button></div>
    </div>}
  </section>;
}

function VideoEditor({ id, onClose, onSaved }: { id: string; onClose: () => void; onSaved: () => void }) {
  const { data, error, loading, refresh } = useApi<{ video: YouTubeVideo }>(`/api/youtube?videoId=${encodeURIComponent(id)}`);
  const [saved, setSaved] = useState(false);
  return <>
    {saved && <Notice tone="success">YouTube update saved. The latest video settings are loaded below.</Notice>}
    {loading ? <Loading rows={5} /> : error ? <Notice tone="error">{error}</Notice> : data && <VideoForm key={data.video.etag} video={data.video} onClose={onClose} onSaved={() => { setSaved(true); void refresh(); onSaved(); }} />}
    <button className="button secondary compact" onClick={() => { setSaved(false); void refresh(); }}>Reload video settings (discard edits)</button>
  </>;
}

export default function YouTubePage() {
  const [pages, setPages] = useState<string[]>([""]);
  const [selected, setSelected] = useState("");
  const token = pages[pages.length - 1];
  const { data, error, loading, refresh } = useApi<YouTubeOverview>(`/api/youtube${token ? `?pageToken=${encodeURIComponent(token)}` : ""}`);
  const studio = data ? `https://studio.youtube.com/channel/${data.channel.id}` : "https://studio.youtube.com/";
  const days = data?.analytics.days || [];
  const totals = days.reduce((sum, day) => ({ views: sum.views + day.views, minutes: sum.minutes + day.watchMinutes, subscribers: sum.subscribers + day.subscribersGained - day.subscribersLost }), { views: 0, minutes: 0, subscribers: 0 });
  return <AppShell>
    <PageHeader eyebrow="YOUTUBE · DIRECT CONNECTION" title={data?.channel.title || "YouTube control"} detail="Your live channel, recent uploads, analytics and video controls. Independent of pipeline Drive history."
      action={<div className="toolbar-actions"><button className="button secondary" onClick={() => void refresh()}>↻ Refresh</button><a className="button primary" target="_blank" rel="noreferrer" href={studio}>Open Studio ↗</a></div>} />
    {error && <Notice tone="error">{error} Configure the server YouTube token, not the Drive token.</Notice>}
    {loading ? <Loading rows={6} /> : data && <>
      <div className="stat-grid">
        <div className="stat-card"><div className="stat-label">Subscribers</div><strong>{data.channel.subscribers === null ? "Hidden" : Number(data.channel.subscribers).toLocaleString()}</strong><small>YouTube may round this count</small></div>
        <div className="stat-card"><div className="stat-label">Lifetime channel views</div><strong>{Number(data.channel.views).toLocaleString()}</strong><small>Reported by YouTube</small></div>
        <div className="stat-card"><div className="stat-label">Channel videos</div><strong>{Number(data.channel.videos).toLocaleString()}</strong><small>YouTube channel statistic</small></div>
        <div className="stat-card"><div className="stat-label">Last fetched</div><strong className="youtube-time">{formatDate(data.fetchedAt, "time", "Not yet")}</strong><small>Refresh on demand · no background polling</small></div>
      </div>
      <section className="section-block">
        <div className="section-heading"><div><div className="eyebrow">LAST 28 DAYS · THROUGH YESTERDAY</div><h2>Channel analytics</h2></div><small className="muted">{data.analytics.startDate} — {data.analytics.endDate}</small></div>
        {data.analytics.state !== "ok" ? <Notice>{data.analytics.detail}</Notice> : <>
          <p className="muted">{totals.views.toLocaleString()} views · {(totals.minutes / 60).toFixed(1)} watch hours · {totals.subscribers >= 0 ? "+" : ""}{totals.subscribers} net subscribers. Analytics are delayed and can differ from real-time counts.</p>
          {days.length ? <div className="youtube-table-scroll"><table className="youtube-table"><thead><tr><th>Date</th><th>Views</th><th>Watch minutes</th><th>Avg. duration</th><th>Avg. viewed</th><th>Subs + / −</th></tr></thead><tbody>
            {[...days].reverse().map((day) => <tr key={day.date}><td>{day.date}</td><td>{day.views.toLocaleString()}</td><td>{day.watchMinutes.toFixed(1)}</td><td>{Math.round(day.averageSeconds)} sec</td><td>{day.retentionPercent.toFixed(1)}%</td><td>+{day.subscribersGained} / −{day.subscribersLost}</td></tr>)}
          </tbody></table></div> : <div className="empty-state">No analytics rows available for this date window yet.</div>}
        </>}
      </section>
      <section className="section-block">
        <div className="section-heading"><div><div className="eyebrow">CHANNEL UPLOADS · INCLUDING NON-PIPELINE VIDEOS</div><h2>Recent videos</h2></div><span className="count-chip">Page {pages.length}</span></div>
        <div className="youtube-videos">{data.videos.map((video) => <article className="panel youtube-video" key={video.id}>
          {video.thumbnailUrl && <Image unoptimized width={320} height={180} src={video.thumbnailUrl} alt="" />}
          <div className="youtube-video-info"><h3>{video.title}</h3><StatusPill status={video.publishAt ? "scheduled" : video.privacy} />
            <p className="muted small">{Number(video.views).toLocaleString()} views · {Number(video.likes).toLocaleString()} likes · {Number(video.comments).toLocaleString()} comments</p>
            <small className="muted">{video.publishAt ? `Scheduled: ${formatDate(video.publishAt)}` : video.publishedAt ? `Uploaded/published: ${formatDate(video.publishedAt)}` : "Date unavailable"}</small>
            <div className="toolbar-actions"><button className="button secondary compact" onClick={() => setSelected(video.id)}>Manage video</button><a className="text-link" href={`https://studio.youtube.com/video/${video.id}/edit`} target="_blank" rel="noreferrer">Studio ↗</a></div>
          </div>
        </article>)}</div>
        {!data.videos.length && <div className="empty-state">No accessible uploads on this page.</div>}
        <div className="toolbar-actions youtube-pagination"><button className="button secondary" disabled={pages.length === 1} onClick={() => { setSelected(""); setPages((current) => current.slice(0, -1)); }}>Previous</button><button className="button secondary" disabled={!data.nextPageToken} onClick={() => { if (data.nextPageToken) { setSelected(""); setPages((current) => [...current, data.nextPageToken!]); } }}>Next videos</button></div>
      </section>
    </>}
    {selected && <div className="section-block"><VideoEditor key={selected} id={selected} onClose={() => setSelected("")} onSaved={() => void refresh()} /></div>}
  </AppShell>;
}
