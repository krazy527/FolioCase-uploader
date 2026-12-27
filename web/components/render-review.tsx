"use client";

import { useRef, useState } from "react";
import { record } from "@/lib/channel-profile";
import { audioLevel } from "@/lib/audio-level";
import { videoStyleReport } from "@/lib/video-style";
import { postJson, useApi } from "@/components/ui";
import type { EpisodeSection } from "@/lib/episode-library";
import type { DriveFile } from "@/lib/drive";

type Row = Record<string, unknown>;
type Render = { previewFiles: DriveFile[]; previewRecords: Row; previewFolder?: DriveFile };
const media = (id: string) => `/api/drive/media?fileId=${encodeURIComponent(id)}`;

type PlayerGroup = {
  players: { current: (HTMLVideoElement | null)[] };
  comparing: boolean;
  saved?: boolean;
};

function Cut({ render, short, players, comparing, saved }: PlayerGroup & { render: Render; short: boolean }) {
  const slot = (saved ? 2 : 0) + Number(short);
  const [error, setError] = useState("");
  async function playAt(time: number) {
    const video = players.current[slot];
    if (!video) return;
    if (time >= video.duration) {
      setError("This cut ends before that position.");
      return;
    }
    try {
      setError("");
      video.currentTime = time;
      await video.play();
    } catch {
      setError("Playback failed. Use the video controls to try again.");
    }
  }
  const movie = render.previewFiles.find((file) => file.name === (short ? "short.mp4" : "episode.mp4"));
  const poster = render.previewFiles.find((file) => file.name === "thumbnail.jpg");
  const board = record(render.previewRecords[short ? "short_timed_storyboard.json" : "timed_storyboard.json"]);
  const level = audioLevel(render.previewRecords["preview.json"], short ? "short.mp4" : "episode.mp4");
  const rows = Array.isArray(board.sound_effects) ? board.sound_effects.map(record) : [];
  const placed = rows.filter((cue) => cue.status === "used").length;
  if (!movie) return null;
  return <section>
    <h3>{short ? "Short" : "Long"} preview</h3>
    <video key={movie.id} ref={(node) => { players.current[slot] = node; }} controls preload="metadata"
      onPlay={() => players.current.forEach((player, index) => { if (index !== slot) player?.pause(); })}
      poster={!short && poster ? media(poster.id) : undefined} src={media(movie.id)} />
    {comparing && <button type="button" className="button compact secondary" onClick={() => {
      const other = players.current[slot + (saved ? -2 : 2)];
      if (other) void playAt(other.currentTime);
      else setError("The other version has no matching cut.");
    }}>Play from the {saved ? "current" : "saved"} {short ? "Short" : "Long"} position</button>}
    {error && <p role="alert">{error}</p>}
    {level && <p className={level.warnings.length ? "notice-warning" : "muted"} role={level.warnings.length ? "alert" : undefined}>
      Audio · {level.summary}{level.warnings.length > 0 && <> · {level.warnings.join("; ")}</>}</p>}
    {!!rows.length && <details open={!placed}>
      <summary>{placed} of {rows.length} effects mixed{!placed && " · all skipped"}</summary>
      {rows.map((cue, i) => <div key={i} className="finding">
        <b>Scene {String(cue.scene_id)} · {String(cue.kind || "effect").replaceAll("_", " ")}</b>
        {cue.status === "used" && typeof cue.start_seconds === "number" ?
          <button type="button" className="button compact secondary"
            onClick={() => void playAt(Math.max(0, Number(cue.start_seconds) - 1))}>Listen near {cue.start_seconds.toFixed(2)} s</button>
          : <small>{String(cue.reason || cue.status)}</small>}
        {typeof cue.repair === "string" && <small>{cue.repair} · requested end {Number(cue.requested_end_seconds).toFixed(2)} s · actual end {Number(cue.end_seconds).toFixed(2)} s</small>}
      </div>)}
    </details>}
  </section>;
}

function Pair(props: PlayerGroup & { render: Render }) {
  return <div className="portal-preview-grid"><Cut {...props} short={false} /><Cut {...props} short /></div>;
}

export function RenderReview({ data, section, onComparisonChange }: {
  data: Render & { variants: DriveFile[]; folder: DriveFile }; section: EpisodeSection;
  onComparisonChange: () => void;
}) {
  const players = useRef<(HTMLVideoElement | null)[]>([]);
  const [variant, setVariant] = useState("");
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState("");
  const trials = section === "trials";
  const url = (trials ? "/api/episodes" : "/api/preview-versions") +
    "?section=" + section + "&id=" + encodeURIComponent(data.folder.id);
  const versions = useApi<{ variants: DriveFile[] }>(trials ? "" : url);
  const variants = (trials ? data.variants : versions.data?.variants || [])
    .filter((item) => item.id !== data.previewFolder?.id);
  const preview = record(data.previewRecords["preview.json"]);
  const code = typeof preview.preview_sha256 === "string" ? preview.preview_sha256 : "";
  async function save() {
    setNotice("");
    setSaving(true);
    try {
      await postJson("/api/preview-versions", { id: data.folder.id, code });
      setNotice("Saved both cuts in Drive. Run a new preview to compare the changes.");
      await versions.refresh();
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not save this version.");
    } finally {
      setSaving(false);
    }
  }
  const questions = Object.values(record(record(preview.metadata).story_scorecard || preview.story_scorecard))
    .map(record).filter((row) => typeof row.question === "string");
  const similarFrames = record(record(preview.metadata).visual_similarity).near_duplicates;
  const lookChecks = record(record(record(preview.metadata).visual_similarity).look).look_checks;
  const audioRepeats = record(preview.metadata).audio_repeats;
  const missingRights = record(record(preview.metadata).asset_rights).missing;
  const style = videoStyleReport(preview.metadata);
  const takeLab = record(record(preview.metadata).takelab);
  const checks = Array.isArray(takeLab.creator_review)
    ? takeLab.creator_review.filter((item): item is string => typeof item === "string") : [];
  const comparison = useApi<Render>(variant ? url + "&variant=" + encodeURIComponent(variant) : "");
  return <>
    {!trials && code && <h3>Current preview · {code.slice(0, 12)}</h3>}
    {checks.length > 0 && <section className="notice-warning">
      <strong>{takeLab.coverage === "long_and_short"
        ? "Check these animated shots before approving"
        : `Check Long scene ${String(takeLab.scene_id)} before approving`}</strong>
      <ul>{checks.map((check, i) => <li key={i}>{check}</li>)}</ul>
    </section>}
    <Pair render={data} players={players} comparing={!!variant && comparison.data?.previewFolder?.id === variant} />
    {!!questions.length && <details>
      <summary>Review questions · {questions.length}</summary>
      <ul>{questions.map((row, i) => <li key={i}>
        {typeof row.timestamp_seconds === "number" && <b>{row.timestamp_seconds.toFixed(1)} s · </b>}
        {String(row.question)}
      </li>)}</ul>
    </details>}
    {Array.isArray(similarFrames) && similarFrames.length > 0 && <details>
      <summary>Similar-looking frames · {similarFrames.length}</summary>
      <ul>{similarFrames.map(record).map((pair, i) => <li key={i}>Scenes {Array.isArray(pair.scene_ids) ? pair.scene_ids.join(", ") : "?"}
        · {Array.isArray(pair.assets) ? pair.assets.join(" / ") : ""} · {String(pair.distance_bits)} of 64 bits differ</li>)}</ul>
      <p className="muted">A perceptual hash flags frames that look alike. Check whether the repeat is intended.</p>
    </details>}
    {Array.isArray(lookChecks) && lookChecks.length > 0 && <details>
      <summary>Check a character’s look · {lookChecks.length}</summary>
      <ul>{lookChecks.map(record).map((row, i) => <li key={i}>{String(row.character_id)} · scenes {Array.isArray(row.scene_ids) ? row.scene_ids.join(", ") : "?"}
        · {String(row.asset)} · palette distance {String(row.distance)}</li>)}</ul>
      <p className="muted">These frames show one character in colours unlike their other frames, which can mean a wardrobe or
        face change. It is a colour signal only and cannot recognise faces, so look before approving.</p>
    </details>}
    {Array.isArray(audioRepeats) && audioRepeats.length > 0 && <details>
      <summary>Sounds like recent episodes · {audioRepeats.length}</summary>
      <ul>{audioRepeats.map(record).map((row, i) => <li key={i}>{String(row.detail)}</li>)}</ul>
      <p className="muted">Compares the music and effects heard with the newest uploads. Change the music choice or effects
        if the channel is starting to sound the same; it never blocks a release.</p>
    </details>}
    {style && (style.lines.length > 0 || style.fallbacks.length > 0) && <details>
      <summary>Video style · {style.title}{style.fallbacks.length ? ` · ${style.fallbacks.length} still-image fallback${style.fallbacks.length === 1 ? "" : "s"}` : ""}</summary>
      {style.lines.length > 0 && <ul>{style.lines.map((line) => <li key={line}>{line}</li>)}</ul>}
      {style.fallbacks.length > 0 && <><p className="muted">These shots kept the still-image camera move:</p>
        <ul>{style.fallbacks.map((line) => <li key={line}>{line}</li>)}</ul></>}
    </details>}
    {Array.isArray(missingRights) && missingRights.length > 0 &&
      <p role="alert">Check licence or source before release: {missingRights.map(String).join(", ")}</p>}
    {section === "buffer" && code && <details>
      <summary>Keep this version before rerendering</summary>
      <p>Save a private copy of both cuts, thumbnail and available timing boards in this episode’s Drive folder.
        Each new version uses additional Drive storage. Only the current preview can be scheduled.</p>
      <button type="button" className="button secondary" disabled={saving} onClick={save}>
        {saving ? "Copying…" : "Save comparison copy"}
      </button>
      {notice && <p role="status">{notice}</p>}
    </details>}
    {!trials && versions.error && <p role="alert">{versions.error}</p>}
    {!!variants.length && <label className="field-label">Compare another private render
      <select value={variant} onChange={(e) => { setVariant(e.target.value); onComparisonChange(); }}>
        <option value="">Current render only</option>
        {variants.map((item) =>
          <option key={item.id} value={item.id}>{item.name.slice(0, 12)} · {item.modifiedTime}</option>)}
      </select>
    </label>}
    {variant && (comparison.loading ? <p>Loading comparison…</p> : comparison.error ?
      <p role="alert">{comparison.error}</p> : comparison.data?.previewFolder?.id === variant &&
      <><h3>Comparison only · {comparison.data.previewFolder.name.slice(0, 12)}</h3>
        <Pair key={variant} render={comparison.data} players={players} comparing saved />
        {!trials && <p>Release controls apply to the current preview above · {code.slice(0, 12)}</p>}</>)}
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
