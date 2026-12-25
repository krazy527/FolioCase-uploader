"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { Notice, postJson, useApi } from "@/components/ui";
import { RunEstimatePanel } from "@/components/run-estimate-panel";

type Stage = "m1" | "m2";
type Choice = { id: string; episode: string; title: string };
type Details = { scenes: Array<{ id: number; chapter: string }>; approvals: Array<{ code: string; title: string }>;
  previewFolderId?: string; approvalUnavailableReason?: string };
const tasks = {
  m1: [
    ["draft", "Draft next episode"], ["selected", "Draft selected episode"],
    ["selection", "Preview queue selection"], ["trial", "Prepare private trial"],
    ["review", "Review saved episode"], ["refresh", "Refresh artwork"], ["cloudflare", "Check artwork provider"],
  ],
  m2: [
    ["prod", "Production"], ["preview", "Drive Preview"], ["trial", "Private Trial"],
    ["approve", "Approve saved preview"], ["hf", "Prepare HF audio"], ["captions", "Retry captions"],
  ],
};
const sectionLabels: Record<string, string> = { buffer: "Buffer", queue: "Pending queue", archive: "Archive", trials: "Private trials", audition: "Built-in auditions" };
const auditionChoices = [
  { id: "", episode: "meera", title: "Meera dialogue" },
  { id: "", episode: "meera-grounded", title: "Meera grounded dialogue" },
];

function sectionsFor(stage: Stage, task: string) {
  if (stage === "m1" && task === "selected") return ["queue"];
  if (task === "trial") return stage === "m1" ? ["queue", "buffer", "archive", "trials"] : ["trials", "buffer", "archive", "audition"];
  if (["hf", "captions", "review"].includes(task)) return ["buffer", "archive"];
  if (["refresh", "prod", "preview", "approve"].includes(task)) return ["buffer"];
  return [];
}

const artworkChoices = [["reuse", "Reuse saved art"], ["cards", "Local cards"], ["klein", "Klein trial"], ["schnell", "Schnell trial"], ["dev", "Dev trial"]];
const voiceChoices = [["auto", "Automatic"], ["edge-tts", "Edge TTS"], ["hf-parallel", "Indic Parler · parallel"], ["hf-indic-parler", "Indic Parler · local"]];
const avatarChoices = [["auto", "Match the voice"], ["male", "Male"], ["female", "Female"], ["off", "Off"]];
const editorialChoices = [["report", "Report findings"], ["revise", "Revise and recheck"], ["enforce", "Enforce editorial holds"]];

export function WorkflowSelect({ label, value, options, onChange, required }: {
  label: string; value: string; options: readonly (readonly string[])[]; onChange: (value: string) => void; required?: boolean;
}) {
  return <label className="field-label">{label}<select aria-label={label} required={required} value={value} onChange={(event) => onChange(event.target.value)}>
    {options.map(([key, text]) => <option value={key} key={key}>{text}</option>)}
  </select></label>;
}

export function PipelineRunForm({ stage, initialEpisode = "" }: { stage: Stage; initialEpisode?: string }) {
  const [task, setTask] = useState(stage === "m1" ? (initialEpisode ? "selected" : "draft") : "prod");
  const options = sectionsFor(stage, task);
  const [location, setLocation] = useState("");
  const section = options.includes(location) ? location : options[0] || "";
  const [episodeId, setEpisodeId] = useState(initialEpisode);
  const [target, setTarget] = useState("");
  const [approval, setApproval] = useState("");
  const [voice, setVoice] = useState("auto");
  const [avatar, setAvatar] = useState("auto");
  const [music, setMusic] = useState("");
  const [editorial, setEditorial] = useState("report");
  const [art, setArt] = useState("reuse");
  const [trialOutput, setTrialOutput] = useState("preview");
  const [cloudflare, setCloudflare] = useState("access");
  const [advanced, setAdvanced] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ text: string; error: boolean } | null>(null);

  const listing = useApi<{ items: Choice[] }>(section && section !== "audition" ? `/api/workflow-options?section=${section}` : "");
  const items = section === "audition" ? auditionChoices : listing.data?.items ?? [];
  const selected = items.find((item) => item.episode === episodeId);
  const needsDetails = (stage === "m2" && task === "trial") || task === "refresh" || task === "approve";
  const detailFlag = task === "approve" ? "&approval=true" : task === "trial" ? "&trial=true" : "";
  const detail = useApi<Details>(selected?.id && needsDetails
    ? `/api/workflow-options?section=${section}&id=${encodeURIComponent(selected.id)}${detailFlag}` : "");
  const optionalEpisode = task === "prod" || task === "preview" ||
    (task === "trial" && (section === "queue" || section === "trials"));
  const productionSettings = stage === "m2" && (task === "prod" || task === "preview");
  const allowMusic = productionSettings || (stage === "m2" && task === "trial" && section !== "audition");
  const musicLibrary = useApi<{ tracks: Array<{ id: string; name: string }> }>(allowMusic ? "/api/workflow-options?music=true" : "");
  const canRun = (!section || !!selected || (optionalEpisode && !episodeId)) &&
    !(productionSettings && music && !selected) &&
    (task !== "approve" || !!detail.data?.approvals.some((option) => option.code === approval));
  const scenes = detail.data?.scenes ?? [];

  function clearTarget() { setEpisodeId(""); setTarget(""); setApproval(""); setTrialOutput("preview"); }
  function changeTask(value: string) {
    setTask(value);
    setLocation("");
    clearTarget();
    setArt("reuse");
    setMusic("");
    setEditorial("report");
    setAdvanced(false);
    setNotice(null);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!canRun) return;
    const episode = selected?.episode || "";
    const inputs: Record<string, string | boolean> = {};
    if (stage === "m1") {
      if (task === "draft") inputs.editorial_review = editorial;
      if (task === "selected") Object.assign(inputs, { episode, editorial_review: editorial });
      if (task === "selection") inputs.selection_only = true;
      if (task === "trial") Object.assign(inputs, { mode: "trial", trial_episode: episode });
      if (task === "review") Object.assign(inputs, { review_episode: episode, editorial_review: editorial });
      if (task === "cloudflare") inputs.cloudflare_check = cloudflare;
      if (task === "refresh") {
        inputs.refresh_episode = episode;
        if (target.startsWith("scene:")) inputs.refresh_scene = target.slice(6);
        else if (target) inputs.refresh_asset = target;
      }
    } else {
      if (productionSettings) Object.assign(inputs, { mode: task, episode, voice_provider: voice, narrator_avatar: avatar });
      if (task === "trial") Object.assign(inputs, { mode: "trial", trial_episode: episode,
        ...(section !== "audition" ? { trial_scene: target, trial_art: art, narrator_avatar: avatar,
          ...(selected && target && trialOutput === "takelab" ? { trial_takelab: true } : {}) } : {}) });
      if (allowMusic && music) inputs.background_music = music;
      if (task === "hf") inputs.hf_voice_only_episode = episode;
      if (task === "captions") inputs.retry_captions_episode = episode;
    }
    setBusy(true);
    setNotice(null);
    try {
      if (task === "approve" && selected) await postJson("/api/episodes", { action: "approvePreview", id: selected.id, code: approval });
      else await postJson("/api/workflows", { workflow: stage === "m1" ? "m1_write_buffer.yml" : "m2_render_upload.yml", inputs });
      setNotice({ text: "Workflow queued. Follow the run in Actions history.", error: false });
      window.dispatchEvent(new Event("workflow-dispatched"));
    } catch (cause) {
      setNotice({ text: cause instanceof Error ? cause.message : "Workflow could not be queued.", error: true });
    } finally { setBusy(false); }
  }

  return <form className="panel form-panel" onSubmit={submit}>
    <h2>{stage === "m1" ? "M1 · Draft & artwork" : "M2 · Render & release"}</h2>
    <WorkflowSelect label={stage === "m1" ? "Draft action" : "Render action"} value={task} options={tasks[stage]} onChange={changeTask} />
    {task === "preview" && <p className="muted small">Build the complete production preview in Drive. Approve it when you’re ready to schedule the release.</p>}
    {task === "prod" && <p className="muted small">Run the channel’s release policy. Use Drive Preview to review both cuts before scheduling.</p>}
    {task === "trial" && stage === "m2" && <p className="muted small">Render privately with Edge TTS and saved art, trial image access or local cards.</p>}
    {options.length > 1 && <WorkflowSelect label="Episode folder" value={section}
      options={options.map((key) => [key, sectionLabels[key]])} onChange={(value) => { setLocation(value); clearTarget(); }} />}
    {section && <WorkflowSelect label="Episode" required={!optionalEpisode} value={episodeId}
      options={[
        ["", optionalEpisode ? (task === "trial" ? (stage === "m1" ? "Next pending book" : "Latest private trial") : "Next eligible episode") : "Select an episode"],
        ...items.map((item) => [item.episode, item.title === item.episode ? item.episode : `${item.title} · ${item.episode}`]),
      ]} onChange={(value) => { clearTarget(); setEpisodeId(value); }} />}
    {listing.error && section !== "audition" && <Notice tone="error">{listing.error}</Notice>}
    {section === "buffer" && selected?.id && ["prod", "preview", "refresh"].includes(task) && <RunEstimatePanel folderId={selected.id} />}
    {task === "selected" && <p className="muted small">M1 will process only this pending episode now. Imported narration stays as written. Check Buffer for story approval before artwork.</p>}
    {task === "selected" && !listing.loading && !listing.error && !selected && (episodeId || !items.length) &&
      <Notice>{episodeId ? "This episode is no longer pending. Check Buffer or choose another episode." : "No pending episodes. Add one in Queue."}</Notice>}
    {listing.loading && section && section !== "audition" && <p className="muted small">Loading episodes from Drive…</p>}
    {allowMusic && <div>
      <WorkflowSelect label="Background music" value={music} onChange={setMusic} options={[
        ["", "Use saved episode choice"], ["auto", "Automatic"], ["horror_piano", "Horror piano"],
        ...(musicLibrary.data?.tracks ?? []).map((track) => ["file:" + track.id, track.name]),
      ]} />
      {music.startsWith("file:") && <audio className="w-full" aria-label="Selected background music" controls preload="none" key={music}
        src={`/api/drive/media?fileId=${encodeURIComponent(music.slice(5))}`} />}
      {productionSettings && music && !selected && <p className="muted small">Select the episode to save this music choice.</p>}
      {musicLibrary.error && <Notice tone="error">{musicLibrary.error}</Notice>}
      <Link className="text-link small" href="/assets">Add an MP3 to the music library</Link>
    </div>}
    {detail.error && needsDetails && selected && <Notice tone="error">{detail.error}</Notice>}
    {task === "refresh" && selected && <WorkflowSelect label="Artwork to refresh" value={target} onChange={setTarget}
      options={[["", "All artwork"], ["thumbnail", "Thumbnail"], ["short_1", "Short image 1"], ["short_2", "Short image 2"], ["short_3", "Short image 3"],
        ...scenes.map(({ id, chapter }) => [`scene:${id}`, `Scene ${id}${chapter ? ` · ${chapter}` : ""}`])]} />}
    {stage === "m2" && task === "trial" && section !== "audition" && <>
      {selected && <WorkflowSelect label="Trial scene" value={target} onChange={(value) => { setTarget(value); setTrialOutput("preview"); }}
        options={[["", "Whole episode"], ...scenes.map(({ id, chapter }) => [String(id), `Scene ${id}${chapter ? ` · ${chapter}` : ""}`])]} />}
      {selected && target && <WorkflowSelect label="Trial output" value={trialOutput} onChange={setTrialOutput}
        options={[["preview", "Drive preview"], ["takelab", "Drive preview and TakeLab bundle"]]} />}
      <WorkflowSelect label="Trial artwork" value={art} options={artworkChoices} onChange={setArt} />
    </>}
    {task === "approve" && selected && detail.data?.previewFolderId &&
      <Link href={`/episodes?episode=${encodeURIComponent(selected.id)}&tab=preview`}>Review both cuts</Link>}
    {task === "approve" && selected && <WorkflowSelect label="Saved preview title" required value={approval}
      options={[["", "Select a reviewed title"], ...(detail.data?.approvals ?? []).map((item) => [item.code, item.title])]} onChange={setApproval} />}
    {task === "approve" && selected && detail.data && !detail.data.approvals.length &&
      <Notice>{detail.data.approvalUnavailableReason || "No eligible saved preview for this episode."}</Notice>}
    {["draft", "selected", "review"].includes(task) && <WorkflowSelect label="Editorial review" value={editorial} options={editorialChoices} onChange={setEditorial} />}
    {task === "cloudflare" && <WorkflowSelect label="Provider check" value={cloudflare} onChange={setCloudflare}
      options={[["access", "Check access"], ["samples", "Generate artwork samples"]]} />}
    {stage === "m2" && (productionSettings || (task === "trial" && section !== "audition")) && <details open={advanced} onToggle={(event) => setAdvanced(event.currentTarget.open)}>
      <summary>Voice and avatar options</summary>
      {productionSettings && <WorkflowSelect label="Voice provider" value={voice} options={voiceChoices} onChange={setVoice} />}
      <WorkflowSelect label="Narrator avatar" value={avatar} options={avatarChoices} onChange={setAvatar} />
    </details>}
    {notice && <Notice tone={notice.error ? "error" : "success"}>{notice.text}</Notice>}
    <button type="submit" className="button primary" disabled={busy || !canRun || (task === "refresh" && detail.loading)}>{busy ? "Queuing…" : task === "approve" ? "Approve and schedule" : task === "selected" ? "Run M1 for this episode" : "Run workflow"}</button>
  </form>;
}
