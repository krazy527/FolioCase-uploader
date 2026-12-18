"use client";

import { useRef, useState } from "react";
import { record } from "@/lib/channel-profile";
import { useApi } from "@/components/ui";
import type { DriveFile } from "@/lib/drive";

type Row = Record<string, unknown>;
type Render = { previewFiles: DriveFile[]; previewRecords: Row; previewFolder?: DriveFile };
const media = (id: string) => `/api/drive/media?fileId=${encodeURIComponent(id)}`;

function Cut({ render, short }: { render: Render; short: boolean }) {
  const video = useRef<HTMLVideoElement>(null);
  const movie = render.previewFiles.find((file) => file.name === (short ? "short.mp4" : "episode.mp4"));
  const poster = render.previewFiles.find((file) => file.name === "thumbnail.jpg");
  const board = record(render.previewRecords[short ? "short_timed_storyboard.json" : "timed_storyboard.json"]);
  const rows = Array.isArray(board.sound_effects) ? board.sound_effects.map(record) : [];
  const placed = rows.filter((cue) => cue.status === "used").length;
  if (!movie) return null;
  return <section>
    <h3>{short ? "Short" : "Long"} preview</h3>
    <video key={movie.id} ref={video} controls preload="metadata" poster={!short && poster ? media(poster.id) : undefined} src={media(movie.id)} />
    {!!rows.length && <details open={!placed}>
      <summary>{placed} of {rows.length} effects mixed{!placed && " · all skipped"}</summary>
      {rows.map((cue, i) => <div key={i} className="finding">
        <b>Scene {String(cue.scene_id)} · {String(cue.kind || "effect").replaceAll("_", " ")}</b>
        {cue.status === "used" && typeof cue.start_seconds === "number" ?
          <button type="button" className="button compact secondary" onClick={() => {
            if (video.current) {
              video.current.currentTime = Math.max(0, Number(cue.start_seconds) - 1);
              void video.current.play().catch(() => undefined);
            }
          }}>Listen near {cue.start_seconds.toFixed(2)} s</button> : <small>{String(cue.reason || cue.status)}</small>}
        {typeof cue.repair === "string" && <small>{cue.repair} · requested end {Number(cue.requested_end_seconds).toFixed(2)} s · actual end {Number(cue.end_seconds).toFixed(2)} s</small>}
      </div>)}
    </details>}
  </section>;
}

function Pair({ render }: { render: Render }) {
  return <div className="portal-preview-grid"><Cut render={render} short={false} /><Cut render={render} short /></div>;
}

export function RenderReview({ data }: { data: Render & { variants: DriveFile[]; folder: DriveFile } }) {
  const [variant, setVariant] = useState("");
  const preview = record(data.previewRecords["preview.json"]);
  const questions = Object.values(record(record(preview.metadata).story_scorecard || preview.story_scorecard))
    .map(record).filter((row) => typeof row.question === "string");
  const comparison = useApi<Render>(variant ?
    `/api/episodes?section=trials&id=${encodeURIComponent(data.folder.id)}&variant=${encodeURIComponent(variant)}` : "");
  return <>
    <Pair render={data} />
    {!!questions.length && <details>
      <summary>Review questions · {questions.length}</summary>
      <ul>{questions.map((row, i) => <li key={i}>
        {typeof row.timestamp_seconds === "number" && <b>{row.timestamp_seconds.toFixed(1)} s · </b>}
        {String(row.question)}
      </li>)}</ul>
    </details>}
    {data.variants.length > 1 && <label className="field-label">Compare another private render
      <select value={variant} onChange={(e) => setVariant(e.target.value)}>
        <option value="">Current render only</option>
        {data.variants.filter((item) => item.id !== data.previewFolder?.id).map((item) =>
          <option key={item.id} value={item.id}>{item.name} · {item.modifiedTime}</option>)}
      </select>
    </label>}
    {variant && (comparison.loading ? <p>Loading comparison…</p> : comparison.error ?
      <p role="alert">{comparison.error}</p> : comparison.data?.previewFolder?.id === variant &&
      <><h3>Comparison · {comparison.data.previewFolder.name}</h3><Pair render={comparison.data} /></>)}
  </>;
}

export function UsageReport({ records }: { records: Row }) {
  const receipts = Object.entries(records).filter(([name]) => name.startsWith("cost_receipt") && !record(records[name]).read_error);
  if (!receipts.length) return null;
  function counts(row: unknown) {
    return Object.entries(record(row)).filter(([, value]) => typeof value === "number")
      .map(([key, value]) => `${key.replaceAll("_", " ")} ${value}`).join(" · ") || "None recorded";
  }
  return <details className="form-panel">
    <summary>Resource usage · {receipts.length} recent job receipts</summary>
    {receipts.map(([name, value]) => {
      const row = record(value);
      return <div className="finding" key={name}>
        <b>{String(row.stage || "")} · {String(row.mode || "")} · run {String(row.run || "local")} · {Number(row.runner_seconds || 0).toFixed(1)} s</b>
        <span>Text requests · {Array.isArray(row.text) ? row.text.length : "unknown"}</span>
        <span>Media · {counts(row.media)}</span><span>Cache hits · {counts(row.cache)}</span>
      </div>;
    })}
    <small>Shows up to 12 recent workflow receipts. Provider charges are billed separately.</small>
  </details>;
}
