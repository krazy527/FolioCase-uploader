"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { type AuthoredDraft, type AuthoredScene } from "@/lib/authored-queue";
import { creativeModeProblem, presets, type ChannelProfile } from "@/lib/channel-profile";
import { Notice, postJson, useApi } from "@/components/ui";
import { CueEditor } from "@/components/cue-editor";
import type { PresetList } from "@/lib/creative-presets";
import { emptyDirection, validDirections } from "@/lib/production-plan";
import { StoryConcepts } from "@/components/story-concepts";
import { PartPlanner } from "@/components/part-planner";
import { StoryProfileFields } from "@/components/story-profile-fields";
import { defaultStoryProfile } from "@/lib/story-profile";
import { parseEpisode } from "@/lib/episode-import";
import { episodeTemplate, example, soundExample } from "@/lib/episode-examples";
import { bibleProblems } from "@/lib/story-bible-check";
import { cleanBible, emptyBible, StoryBibleEditor, type BibleDraft, type SceneLinks } from "@/components/story-bible-editor";

const mysteryGenre = (genre?: string) => genre === "mystery_thriller_suspense";

const newScene = (): AuthoredScene => ({ chapter: "", narration: "", visual_prompt: "" });
const newDraft = (preset: string): AuthoredDraft => ({ preset, title: "", author: "", category: "",
  rights_reference: "", editorial_notes: "", scenes: [newScene(), newScene()] });

export function AuthoredIntake({ onSave }: { onSave: () => Promise<void> }) {
  const channel = useApi<{ profile: ChannelProfile }>("/api/channel");
  const library = useApi<PresetList>("/api/creative-presets");
  const fallback = channel.data?.profile?.content.preset;
  const [edit, setEdit] = useState<AuthoredDraft | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ id?: string; error?: string }>();
  const [storyJson, setStoryJson] = useState("");
  const [source, setSource] = useState("");
  const [reading, setReading] = useState(false);
  const [copied, setCopied] = useState("");
  const [template, setTemplate] = useState<"cinematic" | "sound" | null>(null);
  const [method, setMethod] = useState<"import" | "manual" | "brief">("import");
  const [bibleMode, setBibleMode] = useState<"guided" | "json">("guided");
  const [guided, setGuided] = useState<{ bible: BibleDraft; links: SceneLinks[] } | null>(null);
  const hindi = /^hi(-|$)/i.test(channel.data?.profile.content.youtube_language || "hi");
  const mode = template ?? (channel.data?.profile.content.made_for_kids || !hindi ? "sound" : "cinematic");
  const { json, prompt, filename } = episodeTemplate(mode);
  let preview: ReturnType<typeof parseEpisode> | undefined;
  let problem = "";
  if (source.trim()) {
    try { preview = parseEpisode(source, channel.data?.profile.content.made_for_kids === true, channel.data?.profile.content.youtube_language); }
    catch (error) { problem = error instanceof Error ? error.message : "Invalid episode."; }
  }
  const imported = preview?.draft as { story_bible?: unknown; scenes?: unknown; story_profile?: { genre?: string } } | undefined;
  const importScenes = Array.isArray(imported?.scenes) ? imported.scenes as Record<string, unknown>[] : [];
  const importProblems = imported?.story_bible ? bibleProblems(imported.story_bible, importScenes, importScenes,
    { mystery: mysteryGenre(imported.story_profile?.genre) }) : [];
  async function readEpisode(file: File) {
    setReading(true);
    setResult(undefined);
    try {
      if (file.size > 1_000_000) throw new Error("Choose a JSON file under 1 MB.");
      const text = await file.text();
      if (!text.trim()) throw new Error("The file is empty.");
      setSource(text);
    } catch (error) {
      setSource("");
      setResult({ error: error instanceof Error ? error.message : "Cannot read file." });
    } finally { setReading(false); }
  }
  const draft = edit ?? newDraft(fallback && fallback !== "book_narration" ? fallback : "original_story");
  const fromBrief = draft.input_kind === "brief";
  const creativeMode = channel.data?.profile.content.creative_mode ?? "auto";
  const briefAllowed = /^(hi|en)(-|$)/i.test(channel.data?.profile.content.youtube_language || "hi") && creativeMode !== "manual";
  function choose(next: "import" | "manual" | "brief") {
    setMethod(next);
    setResult(undefined);
    if (next !== "import") setEdit({ ...draft, input_kind: next === "brief" ? "brief" : "authored" });
  }
  const custom = library.data?.presets.find((item) => item.id === draft.creative_preset_id);
  const content = (channel.data?.profile?.content || {}) as Record<string, unknown>;
  const story = draft.preset === "original_story" ? draft.story_profile : undefined;
  function storyPackage() {
    if (fromBrief || !story) return { scenes: draft.scenes };
    if (bibleMode === "guided") {
      if (!guided) return { scenes: draft.scenes };
      return { story_bible: cleanBible(guided.bible), scenes: draft.scenes.map((scene, i) => ({ ...scene, ...guided.links[i] })) };
    }
    if (!storyJson.trim()) return { scenes: draft.scenes };
    const parsed = JSON.parse(storyJson) as { story_bible?: Record<string, unknown>; scenes?: Record<string, unknown>[] };
    if (!parsed.story_bible || !Array.isArray(parsed.scenes) || parsed.scenes.length !== draft.scenes.length) {
      throw new Error("Story JSON needs story_bible and one scenes entry per authored scene.");
    }
    return { story_bible: parsed.story_bible, scenes: draft.scenes.map((scene, i) => ({ ...scene, ...parsed.scenes?.[i] })) };
  }
  let manualProblems: string[] = [];
  if (!fromBrief && story && (bibleMode === "guided" ? guided : storyJson.trim())) {
    try {
      const pack = storyPackage();
      manualProblems = pack.story_bible ? bibleProblems(pack.story_bible, pack.scenes, pack.scenes as unknown as Record<string, unknown>[],
        { mystery: mysteryGenre(story.genre) }) : [];
    } catch (error) { manualProblems = [error instanceof Error ? error.message : "Check the Story Bible JSON."]; }
  }
  async function makeChannelDefault(field: "genre" | "tone" | "audience_profile", value: string) {
    const saved = channel.data as { profile?: ChannelProfile; revision?: string } | undefined;
    if (!saved?.profile || !saved.revision) return;
    const key = { genre: "story_genre", tone: "story_tone", audience_profile: "story_audience" }[field];
    try {
      const response = await fetch("/api/channel", { method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ revision: saved.revision, profile: { ...saved.profile, content: { ...saved.profile.content, [key]: value } } }) });
      const reply = await response.json();
      if (!response.ok) throw new Error(reply.error || "Could not update the channel default.");
      await channel.refresh();
      window.dispatchEvent(new Event("channel-profile-updated"));
    } catch (error) {
      setResult({ error: error instanceof Error ? error.message : "Could not update the channel default." });
    }
  }
  const field = (name: keyof Omit<AuthoredDraft, "scenes" | "directions">, value: string) => setEdit({ ...draft, [name]: value });
  function updateScene(index: number, key: keyof AuthoredScene, value: string | boolean) {
    setEdit({ ...draft, scenes: draft.scenes.map((scene, i) => i === index ? { ...scene, [key]: value } : scene) });
  }
  async function save(event?: FormEvent, imported?: Record<string, unknown>) {
    event?.preventDefault();
    if (busy || reading) return;
    if (!imported && !fromBrief && draft.directions && !validDirections(draft.directions, draft.scenes)) {
      setResult({ error: "A selected word changed. Update the sound or protected word before saving." });
      return;
    }
    if (!imported && fromBrief && draft.parts && !draft.part_plan) {
      setResult({ error: `Plan the ${draft.parts} parts, or choose One episode, before queueing.` });
      return;
    }
    const modeProblem = imported ? "" : creativeModeProblem(creativeMode, { ...draft, story_profile: story });
    if (modeProblem) {
      setResult({ error: modeProblem });
      return;
    }
    if (!imported && manualProblems.length) {
      setResult({ error: `Fix the Story Bible first: ${manualProblems[0]}` });
      return;
    }
    setBusy(true);
    setResult(undefined);
    try {
      const shared = { ...draft, story_profile: story, story_bible: undefined };
      const reply = await postJson("/api/authored", imported ?? (fromBrief ? { ...shared, scenes: undefined, directions: undefined }
        : { ...shared, selected_concept: undefined, ...storyPackage() }));
      setResult({ id: reply.episodeId });
      if (imported) setSource("");
      else {
        setEdit(null);
        setStoryJson("");
        setGuided(null);
      }
      try { await onSave(); }
      catch { setResult({ id: reply.episodeId, error: "Queue refresh failed. Reload to see the saved episode." }); }
    } catch (error) {
      setResult({ error: error instanceof Error ? error.message : "Could not save episode." });
    } finally { setBusy(false); }
  }
  const scene2 = mode === "cinematic" ? example : soundExample;
  return <section className="panel form-panel authored-panel" aria-labelledby="authored-heading">
    <div className="panel-heading"><div>
      <div className="eyebrow">AUTHORED EPISODE OR BRIEF</div><h2 id="authored-heading">Add an episode</h2>
      <p>Import a finished JSON episode, paste your final narration scene by scene, or let M1 write from a brief.</p>
    </div></div>
    <div className="segmented" role="group" aria-label="How to add the episode">
      <button type="button" aria-pressed={method === "import"} onClick={() => choose("import")}>Import JSON</button>
      <button type="button" aria-pressed={method === "manual"} onClick={() => choose("manual")}>Write final narration</button>
      <button type="button" aria-pressed={method === "brief"} disabled={!briefAllowed} onClick={() => choose("brief")}
        title={briefAllowed ? undefined : creativeMode === "manual" ? "Manual creative mode takes final narration"
          : "Brief writing supports Hindi and English channels"}>Writing brief</button>
    </div>
    {result?.error && <Notice tone="error">{result.error}</Notice>}
    {result?.id && <Notice tone="success">{result.id} was queued. <Link href={`/commands?m1_episode=${encodeURIComponent(result.id)}`}>Select for M1 →</Link></Notice>}
    {method === "import" ? <div className="form-panel">
      <div className="subtle-panel">
        <h3>1 · Get the format</h3>
        <p className="muted">Start from the example or give the AI prompt your story. Check the credit and rights before importing.</p>
        <label className="field-label">Example and AI prompt
          <select value={mode} onChange={(e) => {
            setTemplate(e.target.value === "sound" ? "sound" : "cinematic");
            setCopied("");
          }}>
            <option value="cinematic">Hindi mystery · voices, reusable visuals and sound cues</option>
            <option value="sound">Narrator · sound cues and recurring settings</option>
          </select>
        </label>
        <div className="form-actions">
          <button type="button" className="button secondary" onClick={async () => {
            try { await navigator.clipboard.writeText(prompt); setCopied("Prompt copied. Add your story and credits at the end."); }
            catch { setCopied("Select and copy the prompt below."); }
          }}>Copy AI prompt</button>
          <a className="button secondary" download={filename}
            href={`data:application/json;charset=utf-8,${encodeURIComponent(json)}`}>Download example</a>
          <span role="status" className="muted small">{copied}</span>
        </div>
        <details><summary>View the AI prompt</summary>
          <textarea aria-label="AI prompt" rows={10} readOnly value={prompt} onFocus={(e) => e.target.select()} />
        </details>
        <details>
          <summary>How the add-ons work in scene 2</summary>
          <p lang="hi">{scene2.scenes[1].narration}</p>
          {mode === "cinematic" ? <ul>
            <li><code>location_id</code> and <code>time_id</code> match scene 1. The chapter also matches, so <code>continue_frame</code> can carry the action forward.</li>
            <li><code>character_ids</code> and <code>prop_ids</code> link to the Story Bible. <code>character_states</code> gives Dev a startled expression for this scene.</li>
            <li><code>dialogue_turns</code> gives Dev, Ira and Dev three exact lines. The narrator reads the words between them.</li>
            <li><code>visual_pool</code> defines four frames. Five shots use them in order. The second and fourth shots share <code>s2_dev</code> for Dev’s two lines.</li>
            <li><code>directions[1]</code> requests a drawer slide 250 ms after the second “देव”. The voices stay intact. Effects without reliable timing are skipped.</li>
            <li><code>setup_ids</code> plants the slowing tune as a clue. Scene 3 references it in <code>payoff_ids</code> and the reveal.</li>
            <li>For a series, add <code>series_id</code>, <code>episode_number</code> and <code>recurring_character_ids</code> to <code>story_profile</code>.</li>
          </ul> : <ul>
            <li>Repeat <code>continuity</code> exactly to reuse the setting. Scene 2 also continues the previous frame.</li>
            <li><code>directions[1]</code> belongs to scene 2. The first “पन्ना” triggers rustling. The second triggers a page turn 80 ms later at 30% gain.</li>
            <li><code>protect</code> keeps effects away from “काका” and “चाय”. <code>allow_trim</code> lets the page turn end early. Scene 3 mutes effects only.</li>
          </ul>}
          <label className="field-label">Scene 2 excerpt · download the full example to import
            <textarea rows={12} readOnly value={JSON.stringify({ scene: scene2.scenes[1], direction: scene2.directions[1] }, null, 2)} />
          </label>
        </details>
      </div>
      <div className="subtle-panel">
        <h3>2 · Add your episode</h3>
        <label className="field-label">Episode file<input type="file" accept=".json,application/json" disabled={busy || reading}
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (file) void readEpisode(file);
          }} /></label>
        <label className="field-label">Or paste the episode JSON<textarea rows={8} disabled={busy || reading} value={source}
          placeholder="Paste your complete episode here" onChange={(e) => { setSource(e.target.value); setResult(undefined); }} /></label>
        {problem && <Notice tone="error">{problem}</Notice>}
        {preview && <p><strong>{preview.title}</strong> · {preview.count} scenes ready to import</p>}
        {!!preview?.draft.story_bible && (importProblems.length ? <div className="finding blocker" role="status">
          <b>Fix the Story Bible before importing · {importProblems.length}</b>
          <ul>{importProblems.slice(0, 12).map((row) => <li key={row}>{row}</li>)}</ul></div>
          : <Notice>Story Bible references and clues look consistent. M1 checks them again before artwork. Hindi character voices,
            visual pools and manual sound cues can work together.</Notice>)}
        <div className="form-actions">
          <button type="button" className="button primary" disabled={!preview || busy || reading || importProblems.length > 0}
            onClick={() => preview && void save(undefined, preview.draft)}>{reading ? "Reading…" : busy ? "Saving…" : "Import and add to queue"}</button>
        </div>
      </div>
    </div> : <form className="form-panel" onSubmit={save}>
      <p className="muted">{fromBrief ? "M1 writes an outline and scenes for a private review. Try M1 Trial first to use free providers."
        : "Supply the final narration and visual direction for each scene. Your words are kept exactly."}</p>
      <div className="subtle-panel">
        <h3>Basics</h3>
        <div className="field-grid">
          <label className="field-label" htmlFor="authored-format">Format<select id="authored-format" aria-label="Format"
            value={draft.creative_preset_id || draft.preset} onChange={(e) => {
              const chosen = library.data?.presets.find((row) => row.id === e.target.value);
              const preset = chosen?.base || e.target.value;
              const pinned = chosen?.genre ? { ...defaultStoryProfile(content), genre: chosen.genre, subgenre: chosen.subgenre } : undefined;
              setEdit({ ...draft, preset, creative_preset_id: chosen?.id, creative_preset_version: chosen?.version,
                story_profile: preset === "original_story" ? pinned ?? draft.story_profile : undefined,
                selected_concept: preset === "original_story" ? draft.selected_concept : undefined });
            }}>
            {Object.entries(presets).filter(([key]) => key !== "book_narration").map(([key, title]) => <option key={key} value={key}>{title}</option>)}
            {library.data?.presets.map((item) => <option key={item.id} value={item.id}>{item.name} · v{item.version}</option>)}
          </select></label>
          <label className="field-label">Episode title<input value={draft.title} required maxLength={160} onChange={(e) => field("title", e.target.value)} /></label>
          <label className="field-label">Creator credit<input value={draft.author} required maxLength={120} onChange={(e) => field("author", e.target.value)} /></label>
          <label className="field-label">Category<input value={draft.category} required maxLength={60} onChange={(e) => field("category", e.target.value)} /></label>
        </div>
        {custom && <p className="muted small">{custom.writing} · Review question — {custom.review}</p>}
        {library.error && <Notice tone="error">{library.error}</Notice>}
        {draft.preset === "kids_story" && channel.data?.profile?.content.made_for_kids !== true &&
          <Notice>Set the Made for Kids audience in <Link href="/channel">Channel settings</Link> before adding this episode.</Notice>}
        <label className="field-label">Rights reference<input required value={draft.rights_reference} maxLength={1000} onChange={(e) => field("rights_reference", e.target.value)} placeholder="Original work, license, or clearance reference" /></label>
        <div className="field-grid">
          <label className="field-label">Episode description<textarea value={draft.editorial_notes} rows={2} maxLength={2000} onChange={(e) => field("editorial_notes", e.target.value)} /></label>
          <label className="field-label">Intentional refrain or series line · optional<textarea rows={2} value={draft.refrain || ""}
            maxLength={300} onChange={(e) => field("refrain", e.target.value)} /></label>
        </div>
        <label className="field-label">Thumbnail text · optional<input maxLength={34} value={draft.thumbnail_text || ""}
          placeholder={hindi ? "किसने लिखी ये चिट्ठियाँ?" : "WHO SENT THE LETTERS?"} onChange={(e) => field("thumbnail_text", e.target.value)} />
          <small>Two to six words in the {hindi ? "Hindi" : "channel"} language. The episode title is not printed on the thumbnail.</small></label>
      </div>
      {draft.preset === "original_story" && <div className="subtle-panel">
        <h3>Story profile</h3>
        <label><input type="checkbox" checked={!!story} disabled={!!custom?.genre}
          onChange={(e) => setEdit({ ...draft, story_profile: e.target.checked ? defaultStoryProfile(content) : undefined,
            selected_concept: undefined })} /> Use a genre story profile with a Story Bible, character voices and story review</label>
        {story && <StoryProfileFields profile={story} lockedGenre={custom?.genre}
          inherited={defaultStoryProfile(content)} onMakeDefault={makeChannelDefault}
          onChange={(profile) => setEdit({ ...draft, story_profile: profile })} />}
        {story && fromBrief && <StoryConcepts title={draft.title} brief={draft.brief || ""} profile={story}
          selected={draft.selected_concept} onSelect={(concept) => setEdit({ ...draft, selected_concept: concept })} />}
        {story && fromBrief && <PartPlanner title={draft.title} brief={draft.brief || ""} profile={story}
          parts={draft.parts ?? 1} plan={draft.part_plan}
          onChange={(parts, plan) => setEdit({ ...draft, parts: parts > 1 ? parts : undefined, part_plan: plan })} />}
        {story && !fromBrief && <div className="form-panel">
          <div className="panel-heading"><h3>Story Bible · optional</h3>
            <div className="segmented" role="group" aria-label="Story Bible input">
              <button type="button" aria-pressed={bibleMode === "guided"} onClick={() => setBibleMode("guided")}>Guided editor</button>
              <button type="button" aria-pressed={bibleMode === "json"} onClick={() => setBibleMode("json")}>Paste JSON</button>
            </div></div>
          {bibleMode === "guided" ? guided
            ? <>
              <StoryBibleEditor bible={guided.bible} links={guided.links} sceneCount={draft.scenes.length}
                mystery={mysteryGenre(story.genre)} problems={manualProblems}
                onChange={(bible, links) => setGuided({ bible, links })} />
              <div className="form-actions"><button type="button" className="button secondary compact"
                onClick={() => window.confirm("Remove this Story Bible?") && setGuided(null)}>Remove Story Bible</button></div>
            </>
            : <div className="form-actions"><button type="button" className="button secondary"
                onClick={() => setGuided({ bible: emptyBible(mysteryGenre(story.genre), draft.scenes.length), links: [] })}>
                Start a Story Bible</button>
              <span className="muted small">Locks characters, places and clues so artwork and voices stay consistent.</span></div>
            : <label className="field-label">Story Bible and scene story metadata · JSON
              <textarea rows={6} value={storyJson} onChange={(e) => setStoryJson(e.target.value)}
                placeholder={'{"story_bible": {...}, "scenes": [{"location_id": "home", "character_ids": ["meera"]}, ...]}'} />
              <small>One scenes entry per scene. Your spoken text stays locked.</small>
              {storyJson.trim() && (manualProblems.length
                ? <div className="finding blocker"><b>Fix before queueing</b><ul>{manualProblems.slice(0, 12).map((row) => <li key={row}>{row}</li>)}</ul></div>
                : <span className="muted small">References and clues look consistent.</span>)}
            </label>}
        </div>}
      </div>}
      {draft.preset === "explainer" && <div className="subtle-panel">
        <h3>Source</h3>
        <label className="field-label">Source reference<input required maxLength={300} value={draft.reference || ""} onChange={(e) => field("reference", e.target.value)} /></label>
        <label className="field-label">Source excerpt<textarea required maxLength={1000} rows={4} value={draft.excerpt || ""} onChange={(e) => field("excerpt", e.target.value)} /></label>
      </div>}
      {fromBrief ? <div className="subtle-panel">
        <h3>Brief</h3>
        <label className="field-label">Episode brief<textarea rows={5} required maxLength={3000} value={draft.brief || ""}
          placeholder="Who is listening, what should they feel or understand, and which details matter?" onChange={(e) => field("brief", e.target.value)} /></label>
        <label className="field-label">Opening<select value={draft.opening_choice || "auto"}
          onChange={(e) => field("opening_choice", e.target.value)}>
          <option value="auto">Prefer a fresh opening when the first one repeats</option>
          <option value="primary">Keep the writer’s first opening</option>
          <option value="alternate">Use the alternate if available</option>
        </select></label>
        <label><input type="checkbox" checked={!!draft.standalone_short}
          onChange={(e) => setEdit({ ...draft, standalone_short: e.target.checked })} />
          Compose a standalone Short from exact script excerpts. This can add two or three voice takes. If no excerpts fit, reuse the opening.</label>
      </div> : <div className="subtle-panel">
        <div className="panel-heading"><h3>Scenes · {draft.scenes.length}</h3>
          <label><input type="checkbox" checked={!!draft.directions}
            onChange={(event) => setEdit({ ...draft, directions: event.target.checked ? draft.scenes.map(emptyDirection) : undefined })} />
            Lock spoken text and direct scene sounds</label></div>
        {draft.scenes.map((scene, index) => <fieldset key={index} className="authored-scene">
          <legend>Scene {index + 1}</legend>
          <div className="field-grid">
            <label className="field-label">{draft.preset === "poetry" ? "Stanza or chapter" : "Chapter"}<input value={scene.chapter} required maxLength={50} onChange={(e) => updateScene(index, "chapter", e.target.value)} /></label>
            <label className="field-label">Recurring setting · optional, up to six per episode
              <input list="recurring-settings" maxLength={200} value={scene.continuity || ""}
                placeholder="Same kitchen, green tiles, brass kettle, morning light" onChange={(e) => updateScene(index, "continuity", e.target.value)} />
            </label>
          </div>
          <label className="field-label">Spoken text<textarea value={scene.narration} required rows={4} maxLength={4000} onChange={(e) => updateScene(index, "narration", e.target.value)} /></label>
          <label className="field-label">Visual direction<textarea value={scene.visual_prompt} required rows={2} maxLength={600} onChange={(e) => updateScene(index, "visual_prompt", e.target.value)} /></label>
          {index > 0 && scene.continuity && scene.continuity === draft.scenes[index - 1].continuity &&
            scene.chapter === draft.scenes[index - 1].chapter && ["original_story", "kids_story"].includes(draft.preset) &&
            <label><input type="checkbox" checked={!!scene.continue_frame}
              onChange={(e) => updateScene(index, "continue_frame", e.target.checked)} /> Continue the previous frame’s action when supported</label>}
          {draft.directions && <CueEditor narration={scene.narration} direction={draft.directions[index]}
            onChange={(value) => setEdit({ ...draft, directions: draft.directions?.map((row, i) => i === index ? value : row) })} />}
          {draft.scenes.length > 2 && <div className="form-actions"><button type="button" className="button secondary compact" onClick={() => setEdit({ ...draft, scenes: draft.scenes.filter((_, i) => i !== index),
            directions: draft.directions?.filter((_, i) => i !== index) })}>Remove scene {index + 1}</button></div>}
        </fieldset>)}
        <datalist id="recurring-settings">
          {[...new Set(draft.scenes.map((row) => row.continuity).filter(Boolean))].map((value) => <option key={value} value={value} />)}
        </datalist>
        <div className="form-actions"><button type="button" className="button secondary" disabled={draft.scenes.length >= 24} onClick={() => setEdit({ ...draft, scenes: [...draft.scenes, newScene()],
          directions: draft.directions && [...draft.directions, emptyDirection()] })}>+ Add scene</button>
          <span className="muted small">2–24 scenes</span></div>
      </div>}
      <div className="form-actions">
        <button className="button primary" disabled={busy}>{busy ? "Saving…" : fromBrief && draft.parts ? `Add ${draft.parts} parts to queue` : "Add episode to queue"}</button>
        <button type="button" className="button secondary" disabled={busy || !edit} onClick={() => {
          setEdit(method === "brief" ? { ...newDraft(draft.preset), input_kind: "brief" } : null);
          setStoryJson("");
        }}>Clear form</button>
      </div>
    </form>}
  </section>;
}
