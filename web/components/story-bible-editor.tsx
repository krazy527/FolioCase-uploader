"use client";

import { bibleLimits, voiceRoles } from "@/lib/story-bible-check";
import { label, storyCatalog } from "@/lib/story-profile";

export type BibleLocation = { id: string; name: string; visual_anchor: string; rules?: string[] };
export type BibleCharacter = { id: string; name: string; role: string; age_band: string; appearance_lock: string;
  wardrobe_rules?: string[]; voice?: { voice_role: string } };
export type BibleClue = { id: string; kind: "clue" | "red_herring"; description: string; planted_scene_id: number; evidence?: string };
export type BibleDraft = {
  story_id?: string; premise: string; world: { summary: string; period?: string; locations: BibleLocation[] };
  characters: BibleCharacter[]; continuity_rules?: string[];
  mystery?: { central_question: string; stakes: string; payoff: string; clues: BibleClue[];
    reveal: { scene_id: number; explanation: string; clue_ids: string[] } };
  [key: string]: unknown;
};
export type SceneLinks = { location_id?: string; character_ids?: string[]; mood?: string; [key: string]: unknown };

export const emptyBible = (mystery: boolean, scenes: number): BibleDraft => ({
  premise: "", world: { summary: "", locations: [{ id: "location_1", name: "", visual_anchor: "" }] },
  characters: [{ id: "character_1", name: "", role: "protagonist", age_band: "adult", appearance_lock: "" }],
  ...(mystery ? { mystery: { central_question: "", stakes: "", payoff: "", clues: [],
    reveal: { scene_id: Math.max(1, scenes), explanation: "", clue_ids: [] } } } : {}),
});

const lines = (value: string) => value.split("\n");
const joined = (value?: string[]) => (value ?? []).join("\n");
const trimmed = (value: string[]) => value.map((row) => row.trim()).filter(Boolean);

/** Unique lowercase ID with the given prefix, for newly added rows. */
function nextId(prefix: string, taken: string[]) {
  let number = 1;
  while (taken.includes(`${prefix}_${number}`)) number++;
  return `${prefix}_${number}`;
}

type Props = { bible: BibleDraft; links: SceneLinks[]; sceneCount: number; mystery: boolean; problems: string[];
  onChange: (bible: BibleDraft, links: SceneLinks[]) => void };

export function StoryBibleEditor({ bible, links, sceneCount, mystery, problems, onChange }: Props) {
  const taken = [...bible.world.locations.map((row) => row.id), ...bible.characters.map((row) => row.id),
    ...(bible.mystery?.clues.map((row) => row.id) ?? [])];
  const set = (change: Partial<BibleDraft>) => onChange({ ...bible, ...change }, links);
  const setWorld = (change: Partial<BibleDraft["world"]>) => set({ world: { ...bible.world, ...change } });
  const place = (index: number, change: Partial<BibleLocation>) =>
    setWorld({ locations: bible.world.locations.map((row, i) => i === index ? { ...row, ...change } : row) });
  const person = (index: number, change: Partial<BibleCharacter>) =>
    set({ characters: bible.characters.map((row, i) => i === index ? { ...row, ...change } : row) });
  const story = bible.mystery;
  const setStory = (change: Partial<NonNullable<BibleDraft["mystery"]>>) => story && set({ mystery: { ...story, ...change } });
  const clue = (index: number, change: Partial<BibleClue>) =>
    story && setStory({ clues: story.clues.map((row, i) => i === index ? { ...row, ...change } : row) });
  const link = (index: number, change: SceneLinks) =>
    onChange(bible, Array.from({ length: sceneCount }, (_, i) => i === index ? { ...links[i], ...change } : links[i] ?? {}));
  const scenes = Array.from({ length: sceneCount }, (_, i) => i + 1);

  return <div className="form-panel story-bible-editor">
    {problems.length > 0 ? <div className="finding blocker" role="status"><b>Fix before queueing · {problems.length}</b>
      <ul>{problems.slice(0, 12).map((row) => <li key={row}>{row}</li>)}</ul>
      {problems.length > 12 && <small>and {problems.length - 12} more</small>}</div>
      : <div className="finding" role="status"><b>Story Bible looks consistent</b><span>M1 runs the full check again before writing artwork.</span></div>}

    <details open>
      <summary>Story and world</summary>
      <label className="field-label">Premise<textarea rows={2} maxLength={400} value={bible.premise}
        onChange={(event) => set({ premise: event.target.value })} placeholder="One or two sentences: who wants what, and what stands in the way" /></label>
      <div className="field-grid">
        <label className="field-label">World summary<textarea rows={2} maxLength={400} value={bible.world.summary}
          onChange={(event) => setWorld({ summary: event.target.value })} /></label>
        <label className="field-label">Period · optional<input maxLength={80} value={bible.world.period ?? ""}
          onChange={(event) => setWorld({ period: event.target.value || undefined })} /></label>
      </div>
      <label className="field-label">Continuity rules <small>one per line, up to eight</small><textarea rows={3}
        value={joined(bible.continuity_rules)} onChange={(event) => set({ continuity_rules: lines(event.target.value) })} /></label>
    </details>

    <details open>
      <summary>Locations · {bible.world.locations.length}/{bibleLimits.locations}</summary>
      {bible.world.locations.map((row, index) => <fieldset key={index}>
        <legend>{row.name || row.id}</legend>
        <div className="field-grid three">
          <label className="field-label">ID<input value={row.id} onChange={(event) => place(index, { id: event.target.value })} /></label>
          <label className="field-label">Name<input maxLength={60} value={row.name} onChange={(event) => place(index, { name: event.target.value })} /></label>
          <label className="field-label">Visual anchor<input maxLength={200} value={row.visual_anchor}
            onChange={(event) => place(index, { visual_anchor: event.target.value })} placeholder="What always identifies this place" /></label>
        </div>
        <div className="form-actions"><button type="button" className="button secondary compact" disabled={bible.world.locations.length <= 1}
          onClick={() => setWorld({ locations: bible.world.locations.filter((_, i) => i !== index) })}>Remove location</button></div>
      </fieldset>)}
      <div className="form-actions"><button type="button" className="button secondary compact" disabled={bible.world.locations.length >= bibleLimits.locations}
        onClick={() => setWorld({ locations: [...bible.world.locations, { id: nextId("location", taken), name: "", visual_anchor: "" }] })}>+ Add location</button></div>
    </details>

    <details open>
      <summary>Characters · {bible.characters.length}/{bibleLimits.characters}</summary>
      {bible.characters.map((row, index) => <fieldset key={index}>
        <legend>{row.name || row.id}</legend>
        <div className="field-grid three">
          <label className="field-label">ID<input value={row.id} onChange={(event) => person(index, { id: event.target.value })} /></label>
          <label className="field-label">Name<input maxLength={45} value={row.name} onChange={(event) => person(index, { name: event.target.value })} /></label>
          <label className="field-label">Role<select value={row.role} onChange={(event) => person(index, { role: event.target.value })}>
            {storyCatalog.character_roles.map((key) => <option key={key} value={key}>{label(key)}</option>)}</select></label>
          <label className="field-label">Age band<select value={row.age_band} onChange={(event) => person(index, { age_band: event.target.value })}>
            {storyCatalog.age_bands.map((key) => <option key={key} value={key}>{label(key)}</option>)}</select></label>
          <label className="field-label">Voice<select value={row.voice?.voice_role ?? ""}
            onChange={(event) => person(index, { voice: event.target.value ? { voice_role: event.target.value } : undefined })}>
            <option value="">Silent · narrator speaks for them</option>
            {voiceRoles.map((key) => <option key={key} value={key}>{label(key)}</option>)}</select></label>
        </div>
        <div className="field-grid">
          <label className="field-label">Stable appearance<textarea rows={2} maxLength={300} value={row.appearance_lock}
            onChange={(event) => person(index, { appearance_lock: event.target.value })} placeholder="Face, hair, build — what never changes" /></label>
          <label className="field-label">Wardrobe rules <small>one per line</small><textarea rows={2} value={joined(row.wardrobe_rules)}
            onChange={(event) => person(index, { wardrobe_rules: lines(event.target.value) })} /></label>
        </div>
        <div className="form-actions"><button type="button" className="button secondary compact" disabled={bible.characters.length <= 1}
          onClick={() => set({ characters: bible.characters.filter((_, i) => i !== index) })}>Remove character</button></div>
      </fieldset>)}
      <div className="form-actions"><button type="button" className="button secondary compact" disabled={bible.characters.length >= bibleLimits.characters}
        onClick={() => set({ characters: [...bible.characters, { id: nextId("character", taken), name: "", role: "supporting",
          age_band: "adult", appearance_lock: "" }] })}>+ Add character</button></div>
    </details>

    {mystery && story && <details open>
      <summary>Mystery · {story.clues.length} clues</summary>
      <div className="field-grid three">
        <label className="field-label">Central question<input maxLength={200} value={story.central_question}
          onChange={(event) => setStory({ central_question: event.target.value })} /></label>
        <label className="field-label">Stakes<input maxLength={200} value={story.stakes} onChange={(event) => setStory({ stakes: event.target.value })} /></label>
        <label className="field-label">Payoff<input maxLength={300} value={story.payoff} onChange={(event) => setStory({ payoff: event.target.value })} /></label>
      </div>
      {story.clues.map((row, index) => <fieldset key={index}>
        <legend>{row.id}</legend>
        <div className="field-grid three">
          <label className="field-label">Kind<select value={row.kind} onChange={(event) => clue(index, { kind: event.target.value as BibleClue["kind"] })}>
            <option value="clue">Clue</option><option value="red_herring">Red herring</option></select></label>
          <label className="field-label">Planted in<select value={row.planted_scene_id} onChange={(event) => clue(index, { planted_scene_id: Number(event.target.value) })}>
            {scenes.map((number) => <option key={number} value={number}>Scene {number}</option>)}</select></label>
          <label className="field-label">ID<input value={row.id} onChange={(event) => clue(index, { id: event.target.value })} /></label>
        </div>
        <label className="field-label">What the viewer notices<input maxLength={200} value={row.description}
          onChange={(event) => clue(index, { description: event.target.value })} /></label>
        <label className="field-label">Exact words from that scene · optional<input maxLength={200} value={row.evidence ?? ""}
          onChange={(event) => clue(index, { evidence: event.target.value || undefined })} /></label>
        <div className="form-actions"><button type="button" className="button secondary compact"
          onClick={() => setStory({ clues: story.clues.filter((_, i) => i !== index),
            reveal: { ...story.reveal, clue_ids: story.reveal.clue_ids.filter((id) => id !== row.id) } })}>Remove clue</button></div>
      </fieldset>)}
      <div className="form-actions"><button type="button" className="button secondary compact" disabled={story.clues.length >= bibleLimits.clues}
        onClick={() => setStory({ clues: [...story.clues, { id: nextId("clue", taken), kind: "clue", description: "", planted_scene_id: 1 }] })}>+ Add clue</button></div>
      <div className="subtle-panel">
        <h3>Reveal</h3>
        <label className="field-label">Reveal scene<select value={story.reveal.scene_id}
          onChange={(event) => setStory({ reveal: { ...story.reveal, scene_id: Number(event.target.value) } })}>
          {scenes.map((number) => <option key={number} value={number}>Scene {number}</option>)}</select></label>
        <label className="field-label">Explanation<textarea rows={2} maxLength={400} value={story.reveal.explanation}
          onChange={(event) => setStory({ reveal: { ...story.reveal, explanation: event.target.value } })} /></label>
        <div className="chip-row">{story.clues.map((row) => <label key={row.id} className="check-field">
          <input type="checkbox" checked={story.reveal.clue_ids.includes(row.id)} onChange={(event) => setStory({ reveal: { ...story.reveal,
            clue_ids: event.target.checked ? [...story.reveal.clue_ids, row.id] : story.reveal.clue_ids.filter((id) => id !== row.id) } })} />
          Uses {row.id}</label>)}</div>
      </div>
    </details>}

    <details open>
      <summary>Scene links</summary>
      {scenes.map((number, index) => <fieldset key={number}>
        <legend>Scene {number}</legend>
        <div className="field-grid">
          <label className="field-label">Location<select value={links[index]?.location_id ?? ""}
            onChange={(event) => link(index, { location_id: event.target.value })}>
            <option value="" disabled>Choose a location</option>
            {bible.world.locations.map((row) => <option key={row.id} value={row.id}>{row.name || row.id}</option>)}</select></label>
          <label className="field-label">Mood · optional<select value={links[index]?.mood ?? ""}
            onChange={(event) => link(index, { mood: event.target.value || undefined })}>
            <option value="">Not set</option>
            {storyCatalog.moods.map((key) => <option key={key} value={key}>{label(key)}</option>)}</select></label>
        </div>
        <div className="chip-row">{bible.characters.map((row) => {
          const present = links[index]?.character_ids ?? [];
          return <label key={row.id} className="check-field"><input type="checkbox" checked={present.includes(row.id)}
            onChange={(event) => link(index, { character_ids: event.target.checked ? [...present, row.id] : present.filter((id) => id !== row.id) })} />
            {row.name || row.id}</label>;
        })}</div>
      </fieldset>)}
    </details>
  </div>;
}

/** The Bible as M1 expects it: blank list rows dropped, optional fields left out. */
export function cleanBible(bible: BibleDraft): BibleDraft {
  return {
    ...bible,
    world: { ...bible.world, locations: bible.world.locations.map((row) => ({ ...row, rules: trimmed(row.rules ?? []) }))
      .map(({ rules, ...row }) => rules.length ? { ...row, rules } : row) },
    characters: bible.characters.map(({ wardrobe_rules, ...row }) => {
      const wardrobe = trimmed(wardrobe_rules ?? []);
      return wardrobe.length ? { ...row, wardrobe_rules: wardrobe } : row;
    }),
    ...(bible.continuity_rules ? { continuity_rules: trimmed(bible.continuity_rules) } : {}),
  };
}
