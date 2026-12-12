"use client";

import { useRef, useState } from "react";
import { AppShell } from "@/components/app-shell";
import { Loading, Notice, PageHeader, postJson, useApi } from "@/components/ui";

type Asset = { id: string; name: string; size?: string; modifiedTime?: string };
type AssetsResponse = { bgm: Asset[]; sfx: Asset[]; expectedBgm: string[] };

export default function AssetsPage() {
  const { data, error, loading, refresh } = useApi<AssetsResponse>("/api/drive?action=assets");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState<"bgm" | "sfx" | null>(null);
  const [failed, setFailed] = useState(false);
  const bgmInput = useRef<HTMLInputElement>(null);
  const sfxInput = useRef<HTMLInputElement>(null);
  const missing = (data?.expectedBgm || []).filter((name) => !data?.bgm.some((asset) => asset.name === name));

  async function upload(files: FileList | File[] | null, kind: "bgm" | "sfx") {
    if (!files?.length || busy) return;
    setBusy(true); setNotice(""); setFailed(false);
    try {
      for (const file of Array.from(files)) {
        if (!(kind === "bgm" ? /\.mp3$/i : /\.(mp3|wav)$/i).test(file.name)) throw new Error(`Unsupported ${kind.toUpperCase()} file: ${file.name}`);
        if (file.size > 3 * 1024 * 1024) throw new Error(`${file.name} is larger than the 3 MB per-file upload limit.`);
        const type = file.type || (file.name.toLowerCase().endsWith(".mp3") ? "audio/mpeg" : "audio/wav");
        const base64 = await new Promise<string>((resolve, reject) => {
          const reader = new FileReader();
          reader.onerror = () => reject(new Error(`Could not read ${file.name}`));
          reader.onload = () => resolve(String(reader.result).split(",")[1] || "");
          reader.readAsDataURL(file);
        });
        await postJson("/api/drive", { action: "uploadAsset", kind, name: file.name, mimeType: type, base64 });
      }
      setNotice(`${files.length} ${kind.toUpperCase()} asset${files.length === 1 ? "" : "s"} uploaded.`);
      await refresh();
    } catch (cause) {
      setFailed(true);
      setNotice(cause instanceof Error ? cause.message : "Upload failed");
    } finally { setBusy(false); }
  }

  return <AppShell>
    <PageHeader eyebrow="GOOGLE DRIVE · STATE" title="Asset library" detail="Keep the soundtrack and sound-effect folders in sync with your video pipeline." />
    {notice && <Notice tone={failed ? "error" : "success"}>{notice}</Notice>}
    {loading ? <Loading rows={5} /> : error ? <Notice tone="error">{error}</Notice> : <>
      <section className="section-block">
        <div className="section-heading"><div><div className="eyebrow">BACKGROUND MUSIC</div><h2>BGM library <span className="count-chip">{data?.bgm.length || 0} / {data?.expectedBgm.length || 42}</span></h2></div>
          <button className="button secondary" disabled={busy} onClick={() => bgmInput.current?.click()}>＋ Upload MP3</button><input ref={bgmInput} hidden type="file" accept=".mp3,audio/mpeg" multiple onChange={(event) => { void upload(event.target.files, "bgm"); event.target.value = ""; }} />
        </div>
        <div className="upload-hint">Use the exact <b>Track - Artist.mp3</b> filename so the pipeline can find it. Each upload is limited to 3 MB to fit serverless request limits.</div>
        <div className={`drop-zone ${dragging === "bgm" ? "dragging" : ""}`} aria-busy={busy} onDragOver={(event) => { event.preventDefault(); setDragging("bgm"); }} onDragLeave={() => setDragging(null)} onDrop={(event) => { event.preventDefault(); setDragging(null); void upload(event.dataTransfer.files, "bgm"); }}>
          <span className="drop-icon">⇧</span><b>{busy ? "Uploading…" : "Drop MP3 background music here"}</b><small>Use the exact expected filename below · up to 3 MB per file</small>
        </div>
        <div className="two-column asset-columns">
          <div className="panel asset-panel"><h3>Missing expected tracks <span className="count-chip">{missing.length}</span></h3>
            {missing.length ? <div className="expected-list">{missing.map((name) => <div key={name}><span className="muted">＋</span>{name}</div>)}</div> : <div className="empty-state">All expected music tracks are present.</div>}
          </div>
          <div className="panel asset-panel"><h3>Uploaded BGM <span className="count-chip">{data?.bgm.length || 0}</span></h3>
            {data?.bgm.length ? <div className="file-list">{data.bgm.map((file) => <div className="asset-file" key={file.id}><span>♫</span><div><b>{file.name}</b><small>{file.size ? `${(Number(file.size) / 1024 / 1024).toFixed(1)} MB` : "Drive audio"}</small></div><audio controls preload="none" src={`/api/drive/media?fileId=${encodeURIComponent(file.id)}`} /></div>)}</div> : <div className="empty-state">No music uploaded.</div>}
          </div>
        </div>
      </section>
      <section className="section-block">
        <div className="section-heading"><div><div className="eyebrow">SOUND EFFECTS</div><h2>SFX library</h2></div>
          <button className="button secondary" disabled={busy} onClick={() => sfxInput.current?.click()}>＋ Upload audio</button><input ref={sfxInput} hidden type="file" accept=".wav,.mp3,audio/wav,audio/mpeg" multiple onChange={(event) => { void upload(event.target.files, "sfx"); event.target.value = ""; }} />
        </div>
        <div className={`drop-zone ${dragging === "sfx" ? "dragging" : ""}`} aria-busy={busy} onDragOver={(event) => { event.preventDefault(); setDragging("sfx"); }} onDragLeave={() => setDragging(null)} onDrop={(event) => { event.preventDefault(); setDragging(null); void upload(event.dataTransfer.files, "sfx"); }}>
          <span className="drop-icon">⇧</span><b>Drop WAV or MP3 sound effects here</b><small>or use the upload button · up to 3 MB per file</small>
        </div>
        <div className="panel asset-panel">
          <h3>Uploaded effects <span className="count-chip">{data?.sfx.length || 0}</span></h3>
          {data?.sfx.length ? <div className="file-list">{data.sfx.map((file) => <div className="asset-file" key={file.id}><span>♪</span><div><b>{file.name}</b><small>{file.size ? `${(Number(file.size) / 1024 / 1024).toFixed(1)} MB` : "Drive audio"}</small></div><audio controls preload="none" src={`/api/drive/media?fileId=${encodeURIComponent(file.id)}`} /></div>)}</div> : <div className="empty-state">No SFX files found{busy ? " · uploading…" : "."}</div>}
        </div>
      </section>
    </>}
  </AppShell>;
}
