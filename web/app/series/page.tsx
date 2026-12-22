"use client";

import { useState } from "react";
import Image from "next/image";
import { AppShell } from "@/components/app-shell";
import { Loading, Notice, PageHeader, postJson, TabList, TabPanel, useApi, useTabs } from "@/components/ui";
import { formatDate } from "@/lib/format-date";
import type { SeriesLocation, SeriesRecord } from "@/lib/series";

type SeriesList = { series: ({ record: SeriesRecord; revision: string } | { record: null; series_id: string; error: string })[] };

const tabItems = [
  { id: "cast", label: "Cast & portraits" },
  { id: "world", label: "World & rules" },
  { id: "episodes", label: "Episodes" },
];

const lines = (value: string) => value.split("\n").map((line) => line.trim()).filter(Boolean);

function readImage(file: File) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1] || "");
    reader.onerror = () => reject(new Error("Could not read the image."));
    reader.readAsDataURL(file);
  });
}

export default function SeriesPage() {
  const { data, loading, error, refresh } = useApi<SeriesList>("/api/series");
  const [selected, setSelected] = useState("");
  const [notice, setNotice] = useState<{ text: string; failed: boolean }>();
  const [busy, setBusy] = useState(false);
  const tabs = useTabs(tabItems);
  const rows = data?.series || [];
  const current = rows.find((row) => (row.record?.series_id ?? ("series_id" in row ? row.series_id : "")) === selected) ?? rows[0];
  const record = current?.record ?? null;
  const revision = current && "revision" in current ? current.revision : "";

  async function send(payload: Record<string, unknown>, success: string) {
    if (!record) return;
    setBusy(true); setNotice(undefined);
    try {
      await postJson("/api/series", { series_id: record.series_id, revision, ...payload });
      await refresh();
      setNotice({ text: success, failed: false });
    } catch (cause) {
      setNotice({ text: cause instanceof Error ? cause.message : "Could not save the series.", failed: true });
    } finally { setBusy(false); }
  }

  return <AppShell>
    <PageHeader eyebrow="ORIGINAL FICTION" title="Series"
      detail="Lock recurring characters, approve their portraits, and keep places and rules consistent between episodes." />
    {notice && <Notice tone={notice.failed ? "error" : "success"}>{notice.text}</Notice>}
    {loading ? <Loading rows={3} /> : error ? <Notice tone="error">{error}</Notice> : !rows.length ?
      <div className="empty-state panel tall">No series yet. A series record appears after its first episode is released.
        Set a Series ID in the story profile when adding an episode.</div> : <>
      {rows.length > 1 && <label className="field-label narrow-panel">Series
        <select value={record?.series_id ?? selected} onChange={(event) => setSelected(event.target.value)}>
          {rows.map((row) => {
            const id = row.record?.series_id ?? ("series_id" in row ? row.series_id : "");
            return <option key={id} value={id}>{row.record?.title ?? id}</option>;
          })}
        </select></label>}
      {!record ? <Notice tone="error">{current && "error" in current ? current.error : "Series unavailable."}</Notice> : <>
        <div className="episode-toolbar panel">
          <div><div className="eyebrow">SERIES · {record.series_id}</div><h2>{record.title}</h2>
            <div className="chip-row">
              <span className="chip">{record.cast.length} recurring characters</span>
              <span className="chip">{Object.keys(record.episodes).length} episodes</span>
              <span className="chip">{record.locations?.length ?? 0} locations</span>
              {record.require_portrait_approval && <span className="chip accent">Portrait approval required</span>}
              {record.shorts_playlist && <span className="chip accent">Shorts playlist on</span>}
            </div></div>
        </div>
        <TabList items={tabItems} tabs={tabs} label="Series sections" />
        <TabPanel id="cast" tabs={tabs}><CastPanel record={record} busy={busy} send={send} /></TabPanel>
        <TabPanel id="world" tabs={tabs}><WorldPanel key={revision} record={record} busy={busy} send={send} /></TabPanel>
        <TabPanel id="episodes" tabs={tabs}><EpisodesPanel record={record} /></TabPanel>
      </>}
    </>}
  </AppShell>;
}

type PanelProps = { record: SeriesRecord; busy: boolean; send: (payload: Record<string, unknown>, success: string) => Promise<void> };

function CastPanel({ record, busy, send }: PanelProps) {
  const [editing, setEditing] = useState("");
  const [draft, setDraft] = useState({ name: "", appearance_lock: "", wardrobe: "" });
  if (!record.cast.length) return <div className="empty-state panel">The cast is recorded when the first episode is released.</div>;
  return <div className="portal-grid">{record.cast.map((character) => {
    const portrait = record.characters[character.id];
    const open = editing === character.id;
    return <section className="panel form-panel" key={character.id}>
      <div className="panel-heading"><div><div className="eyebrow">{character.role ?? "character"} · {character.id}</div>
        <h2>{character.name}</h2></div>
        {portrait ? <span className={`chip ${portrait.approved ? "accent" : ""}`}>{portrait.approved ? "Approved" : "Needs review"}</span>
          : <span className="chip">No portrait yet</span>}</div>
      <div className="series-character">
        <div className="media-preview series-portrait">{portrait ? <Image unoptimized width={240} height={300}
          src={`/api/drive/media?fileId=${encodeURIComponent(portrait.file_id)}`} alt={`${character.name} portrait`} />
          : <div className="media-empty">The next released episode supplies this portrait.</div>}</div>
        <div className="form-panel">
          <p><b>Appearance</b> · {character.appearance_lock}</p>
          {!!character.wardrobe_rules?.length && <p><b>Wardrobe</b> · {character.wardrobe_rules.join(" · ")}</p>}
          {character.voice && <p><b>Voice</b> · {character.voice.voice_role}</p>}
          {portrait?.source_episode && <p className="muted small">From {portrait.source_episode}
            {portrait.approved_at ? ` · approved ${formatDate(portrait.approved_at, "date")}` : ""}</p>}
        </div>
      </div>
      {portrait && <div className="form-actions">
        {!portrait.approved && <button type="button" className="button primary compact" disabled={busy}
          onClick={() => void send({ action: "approvePortrait", character_id: character.id }, `${character.name}'s portrait approved.`)}>Approve portrait</button>}
        <label className="button secondary compact">Replace with JPEG
          <input type="file" accept="image/jpeg" hidden disabled={busy} onChange={async (event) => {
            const file = event.target.files?.[0];
            event.target.value = "";
            if (!file) return;
            await send({ action: "replacePortrait", character_id: character.id, image: await readImage(file) },
              `${character.name}'s portrait replaced and approved.`);
          }} /></label>
        <button type="button" className="button secondary compact" disabled={busy}
          onClick={() => window.confirm(`Retire ${character.name}'s portrait? The next released episode will supply a new one.`)
            && void send({ action: "resetPortrait", character_id: character.id }, `${character.name}'s portrait retired.`)}>Retire portrait</button>
      </div>}
      {open ? <form className="subtle-panel" onSubmit={(event) => {
        event.preventDefault();
        void send({ action: "saveCharacter", character_id: character.id, name: draft.name, appearance_lock: draft.appearance_lock,
          wardrobe_rules: lines(draft.wardrobe) }, `${draft.name} saved for future episodes.`).then(() => setEditing(""));
      }}>
        <label className="field-label">Name<input required maxLength={45} value={draft.name}
          onChange={(event) => setDraft({ ...draft, name: event.target.value })} /></label>
        <label className="field-label">Stable appearance<textarea required maxLength={300} rows={3} value={draft.appearance_lock}
          onChange={(event) => setDraft({ ...draft, appearance_lock: event.target.value })} /></label>
        <label className="field-label">Wardrobe rules <small>one per line, up to four</small><textarea rows={3} value={draft.wardrobe}
          onChange={(event) => setDraft({ ...draft, wardrobe: event.target.value })} /></label>
        <p className="muted small">Changing the appearance or wardrobe retires the current portrait; the next released episode supplies a new one.</p>
        <div className="form-actions"><button className="button primary compact" disabled={busy}>Save character</button>
          <button type="button" className="button secondary compact" onClick={() => setEditing("")}>Cancel</button></div>
      </form> : <button type="button" className="button secondary compact" disabled={busy} onClick={() => {
        setEditing(character.id);
        setDraft({ name: character.name, appearance_lock: character.appearance_lock, wardrobe: (character.wardrobe_rules ?? []).join("\n") });
      }}>Edit identity</button>}
    </section>;
  })}</div>;
}

function WorldPanel({ record, busy, send }: PanelProps) {
  const [title, setTitle] = useState(record.title);
  const [places, setPlaces] = useState<SeriesLocation[]>(record.locations ?? []);
  const [rules, setRules] = useState((record.continuity_rules ?? []).join("\n"));
  const [shorts, setShorts] = useState(!!record.shorts_playlist);
  const [approval, setApproval] = useState(!!record.require_portrait_approval);
  const edit = (index: number, change: Partial<SeriesLocation>) =>
    setPlaces(places.map((row, i) => i === index ? { ...row, ...change } : row));
  return <form className="form-panel" onSubmit={(event) => {
    event.preventDefault();
    void send({ action: "saveWorld", title, locations: places, continuity_rules: lines(rules), shorts_playlist: shorts,
      require_portrait_approval: approval }, "Series world saved. New episodes use it from their first writing pass.");
  }}>
    <section className="panel form-panel">
      <div className="panel-heading"><div><h2>Series settings</h2><p>The title names the YouTube playlists.</p></div></div>
      <label className="field-label">Series title<input required maxLength={100} value={title} onChange={(event) => setTitle(event.target.value)} /></label>
      <label className="check-field"><input type="checkbox" checked={approval} onChange={(event) => setApproval(event.target.checked)} />
        Hold later episodes until every portrait is approved or replaced</label>
      <label className="check-field"><input type="checkbox" checked={shorts} onChange={(event) => setShorts(event.target.checked)} />
        Also collect the Shorts in a separate “· Shorts” playlist</label>
    </section>
    <section className="panel form-panel">
      <div className="panel-heading"><div><h2>Continuity rules</h2>
        <p>Every episode of the series keeps these. One rule per line, up to eight.</p></div></div>
      <textarea rows={5} aria-label="Continuity rules" value={rules} onChange={(event) => setRules(event.target.value)}
        placeholder="The letters always arrive in yellow envelopes without a postmark" />
    </section>
    <section className="panel form-panel">
      <div className="panel-heading"><div><h2>Recurring locations</h2>
        <p>When a story returns to one of these places, the writer reuses its name, look and rules.</p></div>
        <span className="count-chip">{places.length}/24</span></div>
      {!places.length && <div className="empty-state">Locations are added when episodes are released, or add one here.</div>}
      {places.map((place, index) => <fieldset key={index}>
        <legend>{place.name || `Location ${index + 1}`}</legend>
        <div className="field-grid">
          <label className="field-label">ID<input required pattern="[a-z][a-z0-9_]{0,31}" value={place.id}
            onChange={(event) => edit(index, { id: event.target.value })} /></label>
          <label className="field-label">Name<input required maxLength={60} value={place.name}
            onChange={(event) => edit(index, { name: event.target.value })} /></label>
        </div>
        <label className="field-label">Visual anchor<input required maxLength={200} value={place.visual_anchor}
          onChange={(event) => edit(index, { visual_anchor: event.target.value })} /></label>
        <label className="field-label">Rules <small>one per line, up to five</small><textarea rows={2}
          value={(place.rules ?? []).join("\n")} onChange={(event) => edit(index, { rules: event.target.value.split("\n") })} /></label>
        <div className="form-actions"><button type="button" className="button secondary compact"
          onClick={() => setPlaces(places.filter((_, i) => i !== index))}>Remove location</button></div>
      </fieldset>)}
      <div className="form-actions"><button type="button" className="button secondary compact" disabled={places.length >= 24}
        onClick={() => setPlaces([...places, { id: "", name: "", visual_anchor: "" }])}>+ Add location</button></div>
    </section>
    <div className="save-bar">
      <span className="status">Changes apply to episodes written after saving.</span>
      <button className="button primary" disabled={busy}>Save series world</button>
    </div>
  </form>;
}

function EpisodesPanel({ record }: { record: SeriesRecord }) {
  const episodes = Object.values(record.episodes).sort((a, b) => (a.episode_number ?? 0) - (b.episode_number ?? 0));
  if (!episodes.length) return <div className="empty-state panel">No released episodes yet.</div>;
  return <div className="queue-list">{episodes.map((row) => <article className="queue-row panel" key={row.episode_id}>
    <span className="queue-rank">{row.episode_number ? `E${String(row.episode_number).padStart(2, "0")}` : "—"}</span>
    <div className="queue-book"><b>{row.title ?? row.episode_id}</b><small>{row.episode_id} · released {formatDate(row.released_at, "date")}</small>
      {row.summary && <p>{row.summary}</p>}
      <span className="chip-row">
        {row.youtube_video_id && <a className="chip accent" href={`https://youtu.be/${row.youtube_video_id}`} target="_blank" rel="noopener noreferrer">Long ↗</a>}
        {row.short_video_id && <a className="chip" href={`https://youtu.be/${row.short_video_id}`} target="_blank" rel="noopener noreferrer">Short ↗</a>}
        {row.playlist_status === "added" && <span className="chip">In playlist</span>}
        {row.shorts_playlist_status === "added" && <span className="chip">In Shorts playlist</span>}
      </span></div>
  </article>)}</div>;
}
