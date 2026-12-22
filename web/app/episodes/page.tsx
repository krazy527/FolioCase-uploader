"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AppShell } from "@/components/app-shell";
import { RenderReview, UsageReport } from "@/components/render-review";
import { Loading, Notice, PageHeader, postJson, StatusPill, useApi } from "@/components/ui";
import { record, presets } from "@/lib/channel-profile";
import type { EpisodeSection } from "@/lib/episode-library";
import type { DriveFile } from "@/lib/drive";
import { formatDate } from "@/lib/format-date";

const sections: { key: EpisodeSection; label: string }[] = [
  { key: "buffer", label: "In production" }, { key: "archive", label: "Archive" },
  { key: "trials", label: "Private trials" }, { key: "history", label: "Upload history" },
];
type Row = Record<string, unknown>;
type Library = { items: Row[]; total: number; page: number; pages: number };
type Detail = { folder: DriveFile; files: DriveFile[]; records: Record<string, unknown>; previewFolder?: DriveFile;
  previewFiles: DriveFile[]; previewRecords: Record<string, unknown>; variants: DriveFile[]; approvals: Array<{ title: string; code: string }>;
  approvalUnavailableReason?: string };
const asText = (value: unknown) => typeof value === "string" ? value : "";
const date = (value: unknown) => formatDate(value);
const folderUrl = (id: string) => `https://drive.google.com/drive/folders/${encodeURIComponent(id)}`;
const assetUrl = (id: string) => `https://drive.google.com/file/d/${encodeURIComponent(id)}/view`;
const youtubeId = (value: unknown) => typeof value === "string" && /^[\w-]{11}$/.test(value) ? value : "";
const statusLabel = (row: Row) => asText(row.status) || (youtubeId(row.youtube_video_id) ? (Date.parse(String(row.publish_at)) > Date.now() ? "scheduled" : "uploaded") : "recorded");

function ReceiptLinks({ row }: { row: Row }) {
  const long = youtubeId(row.youtube_video_id);
  const short = youtubeId(row.short_video_id);
  return <span className="episode-links">
    {long && <a className="text-link" href={`https://youtu.be/${long}`} target="_blank" rel="noreferrer">Long ↗</a>}
    {short && <a className="text-link" href={`https://youtu.be/${short}`} target="_blank" rel="noreferrer">Short ↗</a>}
  </span>;
}

function EpisodeDetail({ data, section, initialTab }: { data: Detail; section: EpisodeSection; initialTab: string }) {
  const [tab, setTab] = useState(initialTab);
  const [choice, setChoice] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [sending, setSending] = useState(false);
  const [notice, setNotice] = useState<{ text: string; failed: boolean }>();
  const episode = record(data.records["episode.json"]);
  const script = record(episode.script);
  const profile = record(episode.content_profile);
  const scenes = Array.isArray(script.scenes) ? script.scenes.map(record) : [];
  const progress = script.format_outline || record(record(record(data.records["script_progress.json"]).passes).outline).result;
  const receipt = record(episode.youtube_upload);
  const selected = data.approvals.find((option) => option.code === choice) || data.approvals[0];
  const title = asText(episode.book_title) || data.folder.name;

  async function approve() {
    if (!confirm || !selected) return;
    setSending(true);
    try {
      await postJson("/api/episodes", { action: "approvePreview", id: data.folder.id, code: selected.code });
      setNotice({ text: "Approval workflow queued. Follow the release in Actions.", failed: false });
    } catch (error) {
      setNotice({ text: error instanceof Error ? error.message : "Approval could not be submitted.", failed: true });
    } finally { setSending(false); setConfirm(false); }
  }

  return <article className="panel episode-detail">
    <div className="section-heading"><div><h2>{title}</h2><small className="muted">{data.folder.name} · {asText(episode.category) || "Uncategorized"}</small></div><StatusPill status={statusLabel(episode)} /></div>
    <div className="toolbar-actions">
      <a className="button secondary compact" target="_blank" rel="noreferrer" href={folderUrl(data.folder.id)}>Open Drive folder ↗</a>
      {section === "buffer" && <Link className="button secondary compact" href={`/buffer?episode=${encodeURIComponent(data.folder.id)}`}>Open buffer editor</Link>}
      <ReceiptLinks row={receipt} />
    </div>
    <div className="portal-tabs" aria-label="Episode details">
      {["script", "preview", "reports", "files"].map((item) => <button type="button" className="button compact secondary" key={item} aria-pressed={tab === item} onClick={() => setTab(item)}>{item}</button>)}
    </div>
    {tab === "script" && <div className="episode-script">
      {typeof profile.creative_preset_name === "string" && <p>Preset · {profile.creative_preset_name} · v{String(profile.creative_preset_version)}</p>}
      {Boolean(progress || data.previewRecords["outline.json"]) && <details><summary>Saved outline</summary><pre>{JSON.stringify(progress || data.previewRecords["outline.json"], null, 2)}</pre></details>}
      {scenes.length ? scenes.map((scene, index) => <section className="episode-scene" key={String(scene.scene_id ?? index)}>
        <h3>{String(scene.scene_id ?? index + 1)}. {asText(scene.chapter) || "Scene"}</h3>
        <p lang={asText(profile.youtube_language) || "hi"} style={{ whiteSpace: "pre-line" }}>{asText(scene.narration)}</p>
        {asText(scene.visual_prompt) && <details><summary>Artwork prompt</summary><p>{asText(scene.visual_prompt)}</p></details>}
      </section>) : <Notice>There is no saved script in this folder yet.</Notice>}
    </div>}
    {tab === "preview" && <>
      {notice && <Notice tone={notice.failed ? "error" : "success"}>{notice.text} {!notice.failed && <Link href="/commands">Open Actions</Link>}</Notice>}
      {data.approvalUnavailableReason && <Notice>{data.approvalUnavailableReason}</Notice>}
      {data.previewFolder ? <>
        <RenderReview data={data} section={section} onComparisonChange={() => setConfirm(false)} />
        <UsageReport records={data.records} />
        <a className="text-link" target="_blank" rel="noreferrer" href={folderUrl(data.previewFolder.id)}>All preview assets in Drive ↗</a>
        {data.variants.length > 1 && <details><summary>Other trial renders</summary><ul>{data.variants.map((variant) =>
          <li key={variant.id}><a href={folderUrl(variant.id)} target="_blank" rel="noreferrer">{variant.name} · {date(variant.modifiedTime)}</a></li>)}</ul></details>}
        {selected && <div className="portal-approve">
          <label className="field-label">Title to release<select value={selected.code} onChange={(e) => { setChoice(e.target.value); setConfirm(false); }}>
            {data.approvals.map((option) => <option key={option.code} value={option.code}>{option.title}</option>)}
          </select></label>
          <label className="check-field"><input type="checkbox" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} /> I reviewed both cuts of the current preview and want to schedule this exact version.</label>
          <button className="button primary" disabled={!confirm || sending || notice?.failed === false} onClick={() => void approve()}>{sending ? "Submitting…" : "Approve and schedule"}</button>
        </div>}
      </> : !data.approvalUnavailableReason && <Notice>No saved render preview. Run the relevant workflow from Actions.</Notice>}
    </>}
    {tab === "reports" && <div className="episode-script">
      <UsageReport records={data.records} />
      {receipt.youtube_video_id ? <details open><summary>Upload receipt</summary><pre>{JSON.stringify(receipt, null, 2)}</pre></details> : <Notice>No upload receipt yet.</Notice>}
      {Object.entries({ ...data.records, ...data.previewRecords }).filter(([name]) => !["episode.json", "script_progress.json", "approval_options.json"].includes(name))
        .map(([name, value]) => <details key={name}><summary>{name.replace(/\.json$/, "").replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase())}</summary><pre>{JSON.stringify(value, null, 2)}</pre></details>)}
    </div>}
    {tab === "files" && <div className="episode-files">{[...data.files, ...data.previewFiles].map((file) =>
      <a key={file.id} className="run-row" target="_blank" rel="noreferrer" href={assetUrl(file.id)}><b>{file.name}</b><span className="muted">{date(file.modifiedTime)}</span><span>↗</span></a>)}</div>}
  </article>;
}

export default function EpisodesPage() {
  const [section, setSection] = useState<EpisodeSection>("buffer");
  const [selected, setSelected] = useState("");
  const [initialTab, setInitialTab] = useState("script");
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("");
  const [page, setPage] = useState(1);
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const episode = params.get("episode");
    if (episode && /^[\w-]{10,200}$/.test(episode)) {
      if (params.get("tab") === "preview") setInitialTab("preview");
      setSelected(episode);
    }
  }, []);
  const list = useApi<Library>(`/api/episodes?section=${section}&page=${page}&q=${encodeURIComponent(filter)}`);
  const detail = useApi<Detail>(selected && section !== "history" ? `/api/episodes?section=${section}&id=${encodeURIComponent(selected)}` : "");
  return <AppShell>
    <PageHeader eyebrow="DRIVE LIBRARY" title="Episodes & history" detail="Find scripts, review cuts and upload receipts from across the pipeline."
      action={<button className="button secondary" onClick={() => { void list.refresh(); void detail.refresh(); }}>Refresh</button>} />
    <div className="portal-tabs" aria-label="Episode folders">{sections.map(({ key, label }) =>
      <button className="button secondary" key={key} aria-pressed={section === key} onClick={() => { setSection(key); setSelected(""); setQuery(""); setFilter(""); setPage(1); }}>{label}</button>)}</div>
    <form className="portal-filter" onSubmit={(e) => { e.preventDefault(); setFilter(query); setPage(1); setSelected(""); }}>
      <input aria-label="Search episodes" value={query} onChange={(e) => setQuery(e.target.value)} placeholder={section === "buffer" || section === "trials" ? "Search by episode ID" : "Search by title or episode ID"} />
      <button className="button secondary">Search</button>
      {filter && <button type="button" className="button secondary" onClick={() => { setQuery(""); setFilter(""); setPage(1); }}>Clear</button>}
    </form>
    <div className={section === "history" ? "" : "portal-library"}>
      <section>
        {list.loading ? <Loading /> : list.error ? <Notice tone="error">{list.error}</Notice> : list.data && <>
          <div className="run-list">{list.data.items.length ? list.data.items.map((row, index) => {
            const id = asText(row.id);
            const format = presets[asText(row.format) as keyof typeof presets];
            const label = asText(row.title) || asText(row.book_title) || asText(row.episode_id);
            const info = <><div className="run-main"><b>{label || "Episode"}</b><small>{[asText(row.category), format, date(row.publishAt || row.publish_at || row.modifiedTime)].filter(Boolean).join(" · ")}</small></div><StatusPill status={statusLabel(row)} /></>;
            return section === "history" ? <div className="run-row" key={`${label}-${index}`}>{info}<ReceiptLinks row={row} /></div> :
              <button type="button" className="run-row episode-list-button" aria-pressed={selected === id} key={id} onClick={() => setSelected(id)}>{info}</button>;
          }) : <div className="empty-state">No episodes match this view.</div>}</div>
          <div className="portal-pagination"><small>{list.data.total} records</small><button className="button secondary compact" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button><span>{page} / {list.data.pages}</span><button className="button secondary compact" disabled={page >= list.data.pages} onClick={() => setPage(page + 1)}>Next</button></div>
        </>}
      </section>
      {section !== "history" && (detail.loading ? <Loading /> : detail.error ? <Notice tone="error">{detail.error}</Notice> :
        detail.data ? <EpisodeDetail data={detail.data} key={detail.data.folder.id + (detail.data.approvals[0]?.code || "")} section={section} initialTab={initialTab} /> : <div className="panel empty-state tall">Select an episode to inspect its script and files.</div>)}
    </div>
  </AppShell>;
}
