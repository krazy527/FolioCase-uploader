"use client";

import { useState } from "react";
import Image from "next/image";
import { Notice, postJson } from "@/components/ui";
import type { CastReview } from "@/lib/cast-approval";

/** Character portraits drawn before scene art. Approve them all, or ask M1 to redraw one. */
export function CastReviewPanel({ review, status, files, folderId, onSaved }: { review: CastReview; status?: string;
  files: Record<string, string>; folderId: string; onSaved: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ text: string; failed: boolean }>();
  const waiting = status === "awaiting_visuals" && !review.approved;
  async function send(payload: Record<string, unknown>, success: string) {
    setBusy(true); setNotice(undefined);
    try {
      await postJson("/api/drive", { id: folderId, ...payload });
      setNotice({ text: success, failed: false });
      await onSaved();
    } catch (error) {
      setNotice({ text: error instanceof Error ? error.message : "Could not save the cast decision.", failed: true });
    } finally { setBusy(false); }
  }
  return <section className="panel form-panel">
    <div className="panel-heading"><div><div className="eyebrow">CHARACTER REFERENCES</div><h2>Cast</h2>
      <p>{review.approved ? "Approved. Scene art uses these portraits." : "M1 drew only these portraits and is waiting. Scene art starts after approval."}</p></div>
      <span className={`chip ${review.approved ? "accent" : ""}`}>{review.approved ? "Approved" : "Waiting"}</span></div>
    {notice && <Notice tone={notice.failed ? "error" : "success"}>{notice.text}</Notice>}
    <div className="cast-grid">{review.portraits.map((row) => {
      const file = files[row.image_file.split("/").pop() || ""];
      const take = review.retakes?.[row.character_id] ?? 0;
      return <article className="subtle-panel" key={row.character_id}>
        <div className="media-preview series-portrait">{file ? <Image unoptimized width={240} height={300}
          src={`/api/drive/media?fileId=${encodeURIComponent(file)}`} alt={`${row.name} reference portrait`} />
          : <div className="media-empty">Portrait file not found</div>}</div>
        <b>{row.name}</b>
        {row.appearance && <small className="muted">{row.appearance}</small>}
        {take > 0 && <span className="chip">Take {take + 1}</span>}
        {waiting && <button type="button" className="button secondary compact" disabled={busy}
          onClick={() => void send({ action: "retakePortrait", character_id: row.character_id },
            `A new ${row.name} portrait is requested. Run M1 for this episode to redraw it.`)}>Redraw this portrait</button>}
      </article>;
    })}</div>
    {waiting && <div className="form-actions">
      <button type="button" className="button primary" disabled={busy}
        onClick={() => void send({ action: "approveCast", fingerprint: review.fingerprint },
          "Portraits approved. Run M1 for this episode to draw the scene art.")}>Approve all portraits</button>
      <span className="muted small">To change a look, edit the character in the Story Bible and resubmit instead of redrawing.</span>
    </div>}
  </section>;
}
