"use client";

import { useState } from "react";
import { useApi } from "@/components/ui";
import { reserveChoices, type RunEstimate } from "@/lib/run-estimate";

/** What a render of this buffered episode is likely to request, before the workflow is queued. */
export function RunEstimatePanel({ folderId }: { folderId: string }) {
  const [reserve, setReserve] = useState(0);
  const { data, loading, error } = useApi<{ estimate: RunEstimate }>(
    `/api/drive?action=estimate&id=${encodeURIComponent(folderId)}&reserve=${reserve}`);
  const row = data?.estimate;
  return <details className="subtle-panel" open>
    <summary>Estimate before running</summary>
    {loading ? <p className="muted small">Reading the episode…</p> : error ? <p className="muted small">{error}</p> : row && <>
      <div className="stat-row">
        <span className="chip">{row.freshFrames} new images · {row.cachedFrames} reused</span>
        <span className="chip">{row.portraits} new portraits</span>
        <span className="chip">{row.narrationCharacters.toLocaleString()} narration characters</span>
        <span className="chip">{row.customSounds} custom sounds{row.customSounds ? ` · at most ${row.paidSoundCap} paid` : ""}</span>
      </div>
      <p className="muted small">{row.plannedFrames} planned frames across {row.scenes} scenes within a budget of {row.imageBudget}.
        Cached narration, voices and Drive copies are reused without new requests.</p>
      <label className="field-label">Reserve for retakes<select value={reserve} onChange={(event) => setReserve(Number(event.target.value))}>
        {reserveChoices.map((value) => <option key={value} value={value}>{value ? `${value}%` : "None"}</option>)}</select></label>
      {row.reservePercent > 0 && <p className="small">With a {row.reservePercent}% reserve: up to {row.withReserve.frames} images,
        {" "}{row.withReserve.portraits} portraits and {row.withReserve.narrationCharacters.toLocaleString()} narration characters.
        The reserve is a planning margin; providers, quotas and the per-run AI sound cap still apply.</p>}
    </>}
  </details>;
}
