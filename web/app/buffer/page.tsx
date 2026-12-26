"use client";

import { useEffect, useMemo, useState } from "react";
import Image from "next/image";
import Link from "next/link";
import { AppShell } from "@/components/app-shell";
import { SceneRepairDialog } from "@/components/scene-repair-dialog";
import { CueEditor } from "@/components/cue-editor";
import { PronunciationEditor } from "@/components/pronunciation-editor";
import { DraftReview, hasDraftReview, type DraftReviewData } from "@/components/draft-review";
import { StoryReviewPanel, type StoryEpisode } from "@/components/story-review-panel";
import { CastReviewPanel } from "@/components/cast-review-panel";
import { EpisodeHistoryPanel } from "@/components/episode-history-panel";
import { AutoRepairPanel, type RepairTarget } from "@/components/auto-repair-panel";
import { VisualChecks } from "@/components/visual-checks";
import { assetVisualChecks, sceneVisualChecks } from "@/lib/visual-checks";
import { isExampleFramingFinding, narrationText, sceneWithSegments, type Scene, type SceneFinding } from "@/lib/scene-repair";
import type { CastReview } from "@/lib/cast-approval";
import type { ProductionPlan } from "@/lib/production-plan";
import { Loading, Notice, PageHeader, postJson, StatusPill, TabList, TabPanel, useApi, useTabs } from "@/components/ui";
import { formatDate } from "@/lib/format-date";
import { videoStyles, type VideoStyle } from "@/lib/channel-profile";
import { pinnedVideoStyle, videoStyleLocked } from "@/lib/video-style";

type EpisodeFolder = { id: string; name: string; modifiedTime?: string };
type FileRef = { id: string; name: string; mimeType?: string };
type EpisodePayload = DraftReviewData & {
  production_plan?: ProductionPlan;
  content_profile?: { youtube_language?: string; preset?: string };
  script?: { scenes?: Scene[]; opening_mode?: string; story_spine?: Record<string, unknown>;
    episode_length?: { profile: string; target_minutes: number } };
  duration_review?: { status: string; reason?: string; natural_seconds?: number; duration_seconds?: number };
  [key: string]: unknown;
};
type EpisodeResponse = { episodes?: EpisodeFolder[] } | {
  folder: EpisodeFolder; files: FileRef[]; episode: EpisodePayload; review: Record<string, unknown> | null; progress: Record<string, unknown> | null;
  editRevision?: string;
  castFiles?: Record<string, string>;
  advisory?: { status: string; model: string; summary?: string; suggestions?: {
    scene_id: number | null; category: string; priority: string; observation: string; suggested_change: string;
  }[] } | null;
};

function mediaFor(files: FileRef[], scene: Scene, kind: "image" | "audio") {
  const sceneId = scene.scene_id;
  if (kind === "image") {
    const declared = typeof scene.image_file === "string" ? files.find((file) => file.name === scene.image_file) : undefined;
    return declared || files.find((file) => new RegExp(`scene[_-]0*${sceneId}(?:[_-][a-z0-9]+)?\\.(jpg|jpeg|png)$`, "i").test(file.name));
  }
  return files.find((file) => /eleven_voice_.*\.flac$/i.test(file.name) && new RegExp(`eleven_voice_0*${sceneId}(?:[_-]|\\.)`, "i").test(file.name));
}

/** A creator-requested rewrite of one unlocked scene. The repair dialog shows the result before anything changes. */
function variationFinding(sceneId: number): SceneFinding {
  return { key: `variation-${sceneId}-${Date.now()}`, label: "New variation",
    issue: "Write a fresh variation of this scene: the same events, facts, names, dialogue intent and approximate length, " +
      "with different wording and rhythm.", suggestion: "Keep it consistent with the previous and next scenes." };
}

export default function BufferPage() {
  const [selectedId, setSelectedId] = useState("");
  const [message, setMessage] = useState("");
  const [saving, setSaving] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [failed, setFailed] = useState(false);
  const [repair, setRepair] = useState<{ scene: Scene; finding: SceneFinding } | null>(null);
  const [applied, setApplied] = useState<string[]>([]);
  const folders = useApi<{ episodes: EpisodeFolder[] }>("/api/drive?action=buffer");
  useEffect(() => {
    const episode = new URLSearchParams(window.location.search).get("episode");
    if (episode && /^[\w-]{10,200}$/.test(episode)) setSelectedId(episode);
  }, []);
  const episodeUrl = selectedId ? `/api/drive?action=episode&id=${encodeURIComponent(selectedId)}` : "";
  const selected = useApi<EpisodeResponse>(episodeUrl);
  const data = selected.data && "episode" in selected.data ? selected.data : null;
  const scenes = data?.episode.script?.scenes || [];
  const plan = data?.episode.production_plan;
  const lengthPlan = data?.episode.script?.episode_length;
  const duration = data?.episode.duration_review;
  const measuredSeconds = duration?.duration_seconds ?? duration?.natural_seconds;
  const review = data?.review;
  const issues = useMemo(() => Array.isArray(review?.issues) ? review.issues as Array<Record<string, unknown>> : [], [review]);
  const checkpoint = data?.episode.editorial_review as Record<string, unknown> | undefined;
  const episodeIssues = issues.filter((issue) => issue.scene_id === null);
  const progressPasses = data?.progress?.passes && typeof data.progress.passes === "object"
    ? Object.keys(data.progress.passes as Record<string, unknown>) : [];
  const findings = useMemo(() => {
    const map = new Map<number, Array<Record<string, unknown>>>();
    for (const issue of issues) {
      const sceneId = Number(issue.scene_id);
      if (!Number.isFinite(sceneId)) continue;
      map.set(sceneId, [...(map.get(sceneId) || []), issue]);
      for (const relatedId of Array.isArray(issue.related_scene_ids) ? issue.related_scene_ids : []) {
        const id = Number(relatedId);
        if (Number.isFinite(id) && id !== sceneId) map.set(id, [...(map.get(id) || []), issue]);
      }
    }
    return map;
  }, [issues]);
  const story = data?.episode as StoryEpisode | undefined;
  const storyReady = !!(story?.story_review && story.script?.story_bible);
  const awaitingStory = storyReady && story?.status === "awaiting_visuals";
  const cast = data?.episode.cast_review as CastReview | undefined;
  const locks = (data?.episode.shot_locks ?? {}) as Record<string, unknown>;
  const lockedCount = Object.keys(locks).length;
  const pinnedStyle = pinnedVideoStyle(data?.episode);
  const styleLocked = videoStyleLocked(data?.episode);
  const awaitingCast = !!cast && !cast.approved && data?.episode.status === "awaiting_visuals";
  const episodeTabs = data ? [
    { id: "scenes", label: "Scenes", badge: scenes.length },
    ...(storyReady ? [{ id: "story", label: "Story review", badge: story?.story_review?.findings.length ?? 0 }] : []),
    ...(cast ? [{ id: "cast", label: "Cast", badge: cast.portraits.length }] : []),
    ...(hasDraftReview(data.episode) ? [{ id: "writing", label: "Writing decisions", badge: data.episode.variation_review?.length ?? 0 }] : []),
    ...(data.advisory ? [{ id: "advisory", label: "Second review", badge: data.advisory.suggestions?.length ?? 0 }] : []),
    { id: "history", label: "History" },
  ] : [];
  const tabs = useTabs(episodeTabs, "scenes", "review");

  function applyRepair(segments: string[]) {
    if (!repair || !data) return;
    if (!scenes.includes(repair.scene)) {
      setRepair(null);
      setFailed(true);
      setMessage("This scene changed while the repair was open. Open the finding again to use the latest text.");
      return;
    }
    const edited = sceneWithSegments(repair.scene, segments);
    const updated = scenes.map((scene) => scene === repair.scene ? edited : scene);
    selected.setData({ ...data, episode: { ...data.episode, script: { ...data.episode.script, scenes: updated } } });
    setApplied((keys) => [...keys, repair.finding.key]);
    setDirty(true);
    setRepair(null);
  }

  const repairContext = data ? {
    title: typeof data.episode.book_title === "string" ? data.episode.book_title : undefined,
    author: typeof data.episode.author === "string" ? data.episode.author : undefined,
    openingMode: data.episode.script?.opening_mode, spine: data.episode.script?.story_spine,
  } : {};
  // Scene findings an automatic pass can try: editable narration, a stated issue and a quote that still matches.
  const repairTargets: RepairTarget[] = plan ? [] : issues.flatMap((issue, itemIndex) => {
    if (isExampleFramingFinding(issue)) return [];
    const scene = scenes.find((row) => row.scene_id === issue.scene_id);
    const text = String(issue.issue || issue.summary || "");
    const quotedLine = typeof (issue.claim_trace as { spoken?: unknown } | undefined)?.spoken === "string"
      ? (issue.claim_trace as { spoken: string }).spoken : undefined;
    if (!scene?.narration?.trim() || !text || (quotedLine && !narrationText(scene.narration).includes(narrationText(quotedLine)))) return [];
    return [{ scene, finding: { key: `auto-${scene.scene_id}-${itemIndex}`, label: `${issue.severity || "Finding"} · ${issue.kind || "editorial"}`,
      issue: text, suggestion: typeof issue.suggested_fix === "string" ? issue.suggested_fix : "", quotedLine } }];
  });

  function applyAutoRepairs(repairs: { scene: Scene; segments: string[]; key: string }[]) {
    if (!data || !repairs.length) return;
    const updated = scenes.map((scene) => {
      const repair = repairs.find((row) => row.scene.scene_id === scene.scene_id);
      return repair ? sceneWithSegments(scene, repair.segments) : scene;
    });
    selected.setData({ ...data, episode: { ...data.episode, script: { ...data.episode.script, scenes: updated } } });
    setApplied((keys) => [...keys, ...repairs.map((row) => row.key)]);
    setDirty(true);
    setFailed(false);
    setMessage(`Staged repairs in ${repairs.length} scene${repairs.length === 1 ? "" : "s"}. Review them, choose Save edits, then request a recheck.`);
  }

  function repairButton(scene: Scene | undefined, finding: SceneFinding) {
    if (plan || !scene?.narration?.trim() || !finding.issue) return null;
    if (finding.quotedLine && !narrationText(scene.narration).includes(narrationText(finding.quotedLine))) {
      return <small>Quoted line has changed. Recheck this finding against the current draft.</small>;
    }
    return <div className="finding-actions">
      {applied.includes(finding.key) && <small>Applied to draft · needs recheck</small>}
      <button type="button" className="button compact secondary" disabled={saving}
        onClick={() => setRepair({ scene, finding })}>Repair with Gemini</button>
    </div>;
  }

  async function save() {
    if (!data) return;
    setSaving(true); setMessage(""); setFailed(false);
    try {
      const reply = await postJson("/api/drive", { action: "saveEpisode", id: data.folder.id, episode: data.episode, editRevision: data.editRevision });
      setDirty(false);
      setApplied([]);
      await selected.refresh();
      setMessage(reply?.warning || (plan ? "Direction saved. Run M2 Drive Preview for this episode to review the new mix."
        : reply?.storyRecheck ? "Scene edits saved. Open Story review and choose Re-check story to review the edited story."
        : "Episode edits saved to Drive. Changed scripts need a new editorial review before approval."));
    } catch (error) { setFailed(true); setMessage(error instanceof Error ? error.message : "Save failed"); }
    finally { setSaving(false); }
  }

  async function action(payload: Record<string, unknown>, success: string) {
    if (!data) return;
    setSaving(true); setMessage(""); setFailed(false);
    try {
      await postJson("/api/drive", { id: data.folder.id, episodeName: data.folder.name, ...payload });
      setMessage(success);
      if (payload.action === "approveEpisode" || payload.action === "setShotLocks" || payload.action === "setVideoStyle") {
        void selected.refresh();
      }
    } catch (error) { setFailed(true); setMessage(error instanceof Error ? error.message : "Action failed"); }
    finally { setSaving(false); }
  }

  return <AppShell>
    <PageHeader eyebrow="BUFFER · EDITORIAL" title="Review studio" detail="Inspect drafts scene by scene, resolve editorial holds, and refresh visuals." />
    {message && <Notice tone={failed ? "error" : "success"}>{message}</Notice>}
    {dirty && <Notice>Unsaved scene edits. Save before approving or regenerating visuals. Saving changes invalidates the old review fingerprint.</Notice>}
    {folders.loading ? <Loading rows={4} /> : folders.error ? <Notice tone="error">{folders.error}</Notice> : <div className="studio-layout">
      <aside className="episode-rail panel">
        <div className="section-heading"><div><div className="eyebrow">DRIVE BUFFER</div><h2>Episodes</h2></div><span className="count-chip">{folders.data?.episodes.length || 0}</span></div>
        {!folders.data?.episodes.length ? <div className="empty-state">No buffered episodes found.</div> :
          folders.data.episodes.map((folder) => <button key={folder.id} disabled={saving || dirty} className={`episode-item ${folder.id === selectedId ? "selected" : ""}`} onClick={() => { setSelectedId(folder.id); setDirty(false); setApplied([]); setMessage(""); tabs.select("scenes"); }}>
            <span className="episode-bullet">◉</span><span><b>{folder.name}</b><small>{formatDate(folder.modifiedTime, "date", "Episode draft")}</small></span><span className="chevron">›</span>
          </button>)}
      </aside>
      <section className="studio-main">
        {!selectedId ? <div className="empty-state panel tall">Choose an episode from your Drive buffer to review its scenes.</div> :
          selected.loading ? <Loading rows={4} /> : selected.error ? <Notice tone="error">{selected.error}</Notice> : data ? <>
            <div className="episode-toolbar panel">
              <div><div className="eyebrow">SELECTED DRAFT</div><h2>{data.folder.name}</h2>
                <div className="chip-row">
                  {lengthPlan && <span className="chip">{lengthPlan.profile} · {lengthPlan.target_minutes} min</span>}
                  <span className="chip">{scenes.length} scenes</span>
                  <span className={`chip ${issues.length ? "accent" : ""}`}>{issues.length} findings</span>
                  <span className="chip">{progressPasses.length} checkpoints</span>
                </div>
                <p>Last modified {formatDate(data.folder.modifiedTime, "datetime", "unknown")}</p></div>
              <div className="toolbar-actions">
                {!dirty && <Link className="button secondary" href={`/episodes?episode=${encodeURIComponent(data.folder.id)}&tab=preview`}>Review render preview</Link>}
                {dirty && <button className="button secondary" disabled={saving} onClick={() => { setDirty(false); setApplied([]); void selected.refresh(); }}>Discard edits</button>}
                <button className="button secondary" disabled={saving} onClick={() => void save()}>Save edits</button>
                <button className="button secondary" disabled={saving || dirty}
                  title="Keep every scene's cuts, framing and artwork exactly as in the last preview"
                  onClick={() => void action({ action: "setShotLocks", scene_ids: "all", locked: lockedCount < scenes.length },
                    lockedCount < scenes.length ? "All shots locked. Re-renders keep the previewed cuts and artwork." : "All shots unlocked.")}>
                  {lockedCount < scenes.length ? `🔒 Lock all shots${lockedCount ? ` (${lockedCount}/${scenes.length})` : ""}` : "Unlock all shots"}</button>
                <label className="inline-select" title="A change needs a new Drive Preview. Labels, captions and sound stay the same.">
                  Video style <select className="status-select" value={pinnedStyle ?? ""} disabled={saving || dirty || styleLocked}
                    onChange={(e) => void action({ action: "setVideoStyle", style: e.target.value },
                      `Video style set to ${videoStyles[e.target.value as VideoStyle]?.split(" · ")[0] ?? e.target.value}. Run a new Drive Preview to see it.`)}>
                    {!pinnedStyle && <option value="" disabled>Channel default · set at first preview</option>}
                    {Object.entries(videoStyles).map(([value, name]) => <option key={value} value={value}>{name.split(" · ")[0]}</option>)}
                  </select></label>
                {(!data.episode.content_profile?.preset || data.episode.content_profile.preset === "book_narration") &&
                  (checkpoint?.claim_hold === true
                    ? <button className="button secondary" disabled={saving || dirty || styleLocked}
                        onClick={() => void action({ action: "requestEvidenceReview" }, "Evidence recheck queued for the saved narration. Reopen this episode after M1 finishes.")}>Recheck evidence</button>
                    : <button className="button secondary" disabled={saving || dirty}
                        onClick={() => void action({ action: "requestAdvisoryReview" }, "Advisory review dispatched. Reopen this episode after M1 finishes.")}>Request second review</button>)}
                {checkpoint?.status === "held" && checkpoint.claim_hold !== true &&
                  <button className="button primary" disabled={saving || dirty || !data.review || !checkpoint.script_sha256} onClick={() => void action({ action: "approveEpisode" }, "Editorial approval written for the current review fingerprint.")}>✓ Approve hold</button>}
              </div>
            </div>
            {review && <div className="review-summary panel"><span className="review-icon">✦</span><div><b>Editorial review · {String(review.status || "available")}</b><p>{String(review.summary || "Review findings are attached to relevant scenes below.")}</p></div><StatusPill status={String(review.status || "unknown")} /></div>}
            {awaitingStory && tabs.active !== "story" && <Notice>The story is waiting for approval before artwork is generated.{" "}
              <button type="button" className="text-link" onClick={() => tabs.select("story")}>Open story review →</button></Notice>}
            {awaitingCast && tabs.active !== "cast" && <Notice>Character portraits are waiting for approval before scene art.{" "}
              <button type="button" className="text-link" onClick={() => tabs.select("cast")}>Open cast →</button></Notice>}
            {checkpoint?.claim_hold === true && <Notice tone="error">This draft is held for evidence review. Recheck the saved narration after any edits.</Notice>}
            {duration?.status === "needs_review" && <Notice tone="error">
              {duration.reason || "This episode needs a runtime review."}{typeof measuredSeconds === "number" && ` Measured ${(measuredSeconds / 60).toFixed(1)} minutes.`} The episode is eligible again after narration, voice settings or brand clips change.
            </Notice>}
            {episodeTabs.length > 1 && <TabList items={episodeTabs} tabs={tabs} label="Episode review sections" />}
            <TabPanel id="story" tabs={tabs}>
              <StoryReviewPanel key={data.folder.id} episode={data.episode as StoryEpisode} folderId={data.folder.id}
                onSaved={selected.refresh} />
            </TabPanel>
            <TabPanel id="cast" tabs={tabs}>{cast && <CastReviewPanel review={cast} status={String(data.episode.status ?? "")}
              files={data.castFiles ?? {}} folderId={data.folder.id} onSaved={selected.refresh} />}</TabPanel>
            <TabPanel id="history" tabs={tabs}>{tabs.active === "history" && <EpisodeHistoryPanel folderId={data.folder.id}
              current={data.episode} onLoad={(episode, label) => {
                selected.setData({ ...data, episode: episode as EpisodePayload });
                setDirty(true);
                setFailed(false);
                setMessage(`Loaded the version saved before ${label}. Review the scenes, then choose Save edits to make it current.`);
                tabs.select("scenes");
              }} />}</TabPanel>
            <TabPanel id="writing" tabs={tabs}><DraftReview episode={data.episode} /></TabPanel>
            <TabPanel id="advisory" tabs={tabs}>{data.advisory && <section className="panel form-panel">
              <div className="section-heading"><div><h2>Second review</h2><p className="muted small">{data.advisory.model}</p></div><StatusPill status={data.advisory.status} /></div>
              {data.advisory.summary && <p>{data.advisory.summary}</p>}
              {data.advisory.suggestions?.map((item, index) => <div className="finding" key={index}>
                <b>{item.scene_id === null ? "Whole episode" : `Scene ${item.scene_id}`} · {item.category.replaceAll("_", " ")} · {item.priority}</b>
                <span>{item.observation}</span><small>{item.suggested_change}</small>
                {repairButton(scenes.find((scene) => scene.scene_id === item.scene_id), {
                  key: `advisory-${index}`, issue: item.observation, label: `Advisory · ${item.category}`,
                  suggestion: item.suggested_change,
                })}
              </div>)}
              {!data.advisory.suggestions?.length && <div className="empty-state">No suggestions in this review.</div>}
            </section>}</TabPanel>
            <TabPanel id="scenes" tabs={tabs} className="scene-stack">
            {repairTargets.length > 0 && <AutoRepairPanel targets={repairTargets} scenes={scenes} sources={data.episode.documentary_sources}
              episode={repairContext} disabled={saving || dirty} onApply={applyAutoRepairs} />}
            <VisualChecks corrections={[]} qa={assetVisualChecks(data.episode.script)} />
            {episodeIssues.map((issue, index) => <div className={`finding ${issue.severity === "blocker" ? "blocker" : ""}`} key={index}>
              <b>Whole episode · {String(issue.severity)} · {String(issue.kind)}</b><span>{String(issue.issue)}</span><small>{String(issue.suggested_fix)}</small>
            </div>)}
            {!scenes.length ? <Notice>episode.json does not contain script.scenes.</Notice> : scenes.map((scene, index) => {
              const sceneIssues = findings.get(scene.scene_id) || [];
              const image = mediaFor(data.files, scene, "image");
              const audio = mediaFor(data.files, scene, "audio");
              return <article className={`scene-card ${sceneIssues.some((item) => item.severity === "blocker") ? "has-blocker" : ""}`} key={scene.scene_id}>
                <div className="scene-top"><span className="scene-number">SCENE {String(scene.scene_id).padStart(2, "0")}</span><b>{String(scene.chapter || "Untitled chapter")}</b><span className="scene-spacer" />
                  <button className={`button compact ${locks[String(scene.scene_id)] ? "primary" : "secondary"}`} disabled={saving || dirty}
                    aria-pressed={!!locks[String(scene.scene_id)]}
                    title={locks[String(scene.scene_id)] ? "Shots locked: re-renders keep these cuts and this artwork" : "Lock this scene's previewed shots"}
                    onClick={() => void action({ action: "setShotLocks", scene_ids: [scene.scene_id], locked: !locks[String(scene.scene_id)] },
                      locks[String(scene.scene_id)] ? `Scene ${scene.scene_id} unlocked.` : `Scene ${scene.scene_id} shots locked.`)}>
                    {locks[String(scene.scene_id)] ? "🔒 Locked" : "🔓 Lock shots"}</button>
                  {!plan && scene.narration?.trim() && <button className="button compact secondary" disabled={saving}
                    title="Ask Gemini for a fresh telling of this scene with the same facts and characters. You review it before it applies."
                    onClick={() => setRepair({ scene, finding: variationFinding(scene.scene_id) })}>✦ New variation</button>}
                  <button className="button compact secondary" disabled={saving || dirty || !!locks[String(scene.scene_id)]}
                    title={locks[String(scene.scene_id)] ? "Unlock the scene to refresh its artwork" : undefined}
                    onClick={() => void action({ action: "refreshScene", scene: scene.scene_id }, `Scene ${scene.scene_id} image refresh dispatched.`)}>↻ Refresh image</button></div>
                {sceneIssues.map((issue, itemIndex) => {
                  const exampleFraming = isExampleFramingFinding(issue);
                  return <div className={`finding ${issue.severity === "blocker" ? "blocker" : ""}`} key={`${issue.id || itemIndex}`}>
                  <b>{String(issue.severity || "finding")} · {String(issue.kind || "editorial")}</b>
                  <span>{exampleFraming ? "Check whether this scene actually stages an invented event." : String(issue.issue || issue.summary || "Editorial finding")}</span>
                  {exampleFraming ? <small>Use on-screen disclosure for a genuine original example. Recheck the evidence above.</small>
                    : typeof issue.suggested_fix === "string" && <small>Suggested: {issue.suggested_fix}</small>}
                  {!exampleFraming && issue.scene_id === scene.scene_id && repairButton(scene, {
                    key: `editorial-${scene.scene_id}-${itemIndex}`, label: `${issue.severity || "Finding"} · ${issue.kind || "editorial"}`,
                    issue: String(issue.issue || issue.summary || ""), suggestion: typeof issue.suggested_fix === "string" ? issue.suggested_fix : "",
                    quotedLine: typeof (issue.claim_trace as { spoken?: unknown } | undefined)?.spoken === "string"
                      ? (issue.claim_trace as { spoken: string }).spoken : undefined,
                  })}
                </div>;
                })}
                <div className="scene-content">
                  <div className="scene-fields">
                    <label className="field-label">Narration{plan && " · locked"}<textarea disabled={saving} readOnly={!!plan} rows={5} value={String(scene.narration || "")} onChange={(event) => {
                      setDirty(true);
                      const updated = [...scenes]; updated[index] = { ...scene, narration: event.target.value };
                      selected.setData({ ...data, episode: { ...data.episode, script: { ...data.episode.script, scenes: updated } } });
                    }} /></label>
                    {plan?.schema_version === 1 && plan.directions[index] && <fieldset disabled={saving}>
                      <legend>Direction · revision {plan.revision}</legend>
                      <PronunciationEditor key={data.folder.id + "-" + scene.scene_id} text={scene.narration || ""}
                        defaults={scene.voice_dictionary}
                        language={data.episode.content_profile?.youtube_language || "hi"} saved={scene.pronunciations || []}
                        onChange={(pronunciations) => {
                          setDirty(true);
                          const updated = [...scenes]; updated[index] = { ...scene, pronunciations };
                          selected.setData({ ...data, episode: { ...data.episode, script: { ...data.episode.script, scenes: updated } } });
                        }} />
                      <CueEditor narration={scene.narration || ""} direction={plan.directions[index]} onChange={(value) => {
                        setDirty(true);
                        const directions = plan.directions.map((row, i) => i === index ? value : row);
                        selected.setData({ ...data, episode: { ...data.episode, production_plan: { ...plan, directions } } });
                      }} />
                    </fieldset>}
                    <label className="field-label">Visual prompt · English<textarea disabled={saving} rows={4} value={String(scene.visual_prompt || "")} onChange={(event) => {
                      setDirty(true);
                      const updated = [...scenes]; updated[index] = { ...scene, visual_prompt: event.target.value };
                      selected.setData({ ...data, episode: { ...data.episode, script: { ...data.episode.script, scenes: updated } } });
                    }} /></label>
                    <VisualChecks {...sceneVisualChecks(data.episode.script, scene.scene_id)} />
                    <div className="scene-meta"><span><small>CHAPTER DELIVERY</small><b>{String(scene.chapter_delivery || "—")}</b></span><span><small>LINE DELIVERY</small><b>{String(scene.line_delivery || "—")}</b></span><span><small>SFX CUE</small><b>{String(scene.sfx || "—")}</b></span></div>
                  </div>
                  <div className="preview-stack">
                    <div className="media-preview">{image ? <Image unoptimized width={640} height={360} src={`/api/drive/media?fileId=${encodeURIComponent(image.id)}`} alt={`Scene ${scene.scene_id} visual`} /> : <div className="media-empty">No scene image found</div>}</div>
                    {audio ? <audio controls preload="none" src={`/api/drive/media?fileId=${encodeURIComponent(audio.id)}`} /> : <div className="audio-empty">No ElevenLabs FLAC audio</div>}
                  </div>
                </div>
              </article>;
            })}
            </TabPanel>
            {repair && <SceneRepairDialog key={repair.finding.key} scene={repair.scene} finding={repair.finding}
              previous={scenes[scenes.indexOf(repair.scene) - 1]?.narration}
              next={scenes[scenes.indexOf(repair.scene) + 1]?.narration} sources={data.episode.documentary_sources}
              episode={{ title: typeof data.episode.book_title === "string" ? data.episode.book_title : undefined,
                author: typeof data.episode.author === "string" ? data.episode.author : undefined,
                openingMode: data.episode.script?.opening_mode, spine: data.episode.script?.story_spine }}
              onClose={() => setRepair(null)} onApply={applyRepair} />}
          </> : null}
      </section>
    </div>}
  </AppShell>;
}
