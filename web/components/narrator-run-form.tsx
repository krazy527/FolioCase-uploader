"use client";

import { useState, type FormEvent } from "react";
import { WorkflowSelect } from "@/components/pipeline-run-form";
import { Notice, postJson, useApi } from "@/components/ui";

export function NarratorRunForm() {
  const [section, setSection] = useState("");
  const [episode, setEpisode] = useState("");
  const [audio, setAudio] = useState("");
  const [avatar, setAvatar] = useState("both");
  const [side, setSide] = useState("right");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ text: string; error: boolean } | null>(null);
  const listing = useApi<{ items: Array<{ id: string; episode: string; title: string }> }>(section ? `/api/workflow-options?section=${section}` : "");
  const tracks = useApi<{ audio: Array<{ id: string; name: string }> }>(episode ? `/api/workflow-options?section=${section}&id=${encodeURIComponent(episode)}&audio=true` : "");
  const ready = !section || (!!audio && tracks.data?.audio.some((track) => track.id === audio));

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!ready) return;
    setBusy(true);
    setNotice(null);
    try {
      await postJson("/api/workflows", { workflow: "narrator_preview.yml", inputs: { audio_file_id: audio, avatar, side } });
      setNotice({ text: "Narrator preview queued.", error: false });
      window.dispatchEvent(new Event("workflow-dispatched"));
    } catch (cause) {
      setNotice({ text: cause instanceof Error ? cause.message : "Workflow could not be queued.", error: true });
    } finally { setBusy(false); }
  }

  return <form className="command-card panel" onSubmit={submit}>
    <div><h3>Narrator preview</h3><p>Preview an avatar with a demo or saved voice track.</p></div>
    <WorkflowSelect label="Voice track source" value={section} options={[["", "Demo"], ["buffer", "Buffer"], ["archive", "Archive"], ["trials", "Private trials"]]}
      onChange={(value) => { setSection(value); setEpisode(""); setAudio(""); setAvatar(value ? "male" : "both"); }} />
    {section && <WorkflowSelect label="Voice track episode" value={episode} required onChange={(value) => { setEpisode(value); setAudio(""); }}
      options={[["", "Select an episode"], ...(listing.data?.items ?? []).map((item) => [item.id, item.title === item.episode ? item.episode : `${item.title} · ${item.episode}`])]} />}
    {episode && <WorkflowSelect label="Saved voice track" value={audio} required onChange={setAudio}
      options={[["", tracks.loading ? "Loading audio…" : "Select a track"], ...(tracks.data?.audio ?? []).map((track) => [track.id, track.name])]} />}
    {episode && tracks.data && !tracks.data.audio.length && <Notice>No saved audio in this episode folder.</Notice>}
    {(listing.error || tracks.error) && <Notice tone="error">{listing.error || tracks.error}</Notice>}
    <WorkflowSelect label="Avatar" value={avatar} onChange={setAvatar}
      options={[...(!section ? [["both", "Both"]] : []), ["male", "Male"], ["female", "Female"]]} />
    <WorkflowSelect label="Avatar corner" value={side} onChange={setSide} options={[["right", "Right"], ["left", "Left"]]} />
    {notice && <Notice tone={notice.error ? "error" : "success"}>{notice.text}</Notice>}
    <button className="button primary full" disabled={busy || !ready}>{busy ? "Queuing…" : "Run workflow"}</button>
  </form>;
}
