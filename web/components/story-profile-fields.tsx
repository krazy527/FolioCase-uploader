"use client";

import { useState } from "react";

import { enabledGenres, label, storyCatalog, storyTextLimits, type StoryProfile, type StoryText } from "@/lib/story-profile";

type Props = { profile: StoryProfile; lockedGenre?: string; onChange: (profile: StoryProfile) => void;
  /** The channel defaults this episode started from, to show overrides and offer a reset. */
  inherited?: StoryProfile;
  /** Save this episode's value as the channel default. */
  onMakeDefault?: (field: InheritedField, value: string) => Promise<void>;
};

export type InheritedField = "genre" | "tone" | "audience_profile";
const inheritedLabels: Record<InheritedField, string> = { genre: "Genre", tone: "Tone", audience_profile: "Audience" };

const textLabels: Record<StoryText, string> = {
  premise: "Premise or creator prompt", setting: "Setting", period: "Time period", region: "Region",
  main_character: "Main character concept", must_include: "Must include", avoid: "Avoid",
  content_boundaries: "Content boundaries",
};

function Choice({ name, value, options, optional, onChange }: {
  name: string; value?: string; options: string[]; optional?: string; onChange: (value: string) => void;
}) {
  return <label className="field-label">{name}<select value={value || ""} onChange={(e) => onChange(e.target.value)}>
    {optional !== undefined && <option value="">{optional}</option>}
    {options.map((option) => <option key={option} value={option}>{label(option)}</option>)}
  </select></label>;
}

/** Genre, tone, audience and creative boundaries for one original-fiction episode. */
export function StoryProfileFields({ profile, lockedGenre, onChange, inherited, onMakeDefault }: Props) {
  const [saving, setSaving] = useState("");
  const set = (patch: Partial<StoryProfile>) => onChange({ ...profile, ...patch });
  const [recurring, setRecurring] = useState((profile.recurring_character_ids || []).join(", "));
  const genre = storyCatalog.genres[profile.genre];
  const target = profile.delivery.duration_mode === "target";
  const filled = (Object.keys(storyTextLimits) as StoryText[]).filter((key) => profile[key]).length;
  const overrides = inherited ? (Object.keys(inheritedLabels) as InheritedField[])
    .filter((key) => profile[key] !== inherited[key] && !(key === "genre" && lockedGenre)) : [];
  return <div className="form-panel">
    {inherited && <div className="chip-row" aria-label="Where these settings come from">
      {overrides.length ? overrides.map((key) => <span className="chip accent" key={key}>
        {inheritedLabels[key]} · this episode ({label(String(profile[key]))})
        <button type="button" className="text-link" onClick={() => set(key === "genre"
          ? { genre: inherited.genre, subgenre: undefined } : { [key]: inherited[key] })}>
          Reset to channel default ({label(String(inherited[key]))})</button>
        {onMakeDefault && <button type="button" className="text-link" disabled={!!saving} onClick={async () => {
          setSaving(key);
          try { await onMakeDefault(key, String(profile[key])); } finally { setSaving(""); }
        }}>{saving === key ? "Saving…" : "Make channel default"}</button>}
      </span>) : <span className="chip">Genre, tone and audience follow the channel defaults</span>}
    </div>}
    <div className="field-grid three">
      <label className="field-label">Genre<select value={profile.genre} disabled={!!lockedGenre}
        onChange={(e) => set({ genre: e.target.value, subgenre: undefined })}>
        {enabledGenres().map(([key, row]) => <option key={key} value={key}>{row.label}</option>)}
      </select></label>
      <Choice name="Subgenre" value={profile.subgenre} options={genre?.subgenres || []} optional="Any"
        onChange={(value) => set({ subgenre: value || undefined })} />
      <Choice name="Tone" value={profile.tone} options={storyCatalog.tones} onChange={(tone) => set({ tone })} />
      <Choice name="Mood" value={profile.mood} options={storyCatalog.moods} onChange={(mood) => set({ mood })} />
      <Choice name="Audience" value={profile.audience_profile} options={storyCatalog.audience_profiles}
        onChange={(audience_profile) => set({ audience_profile })} />
      <Choice name="Intensity" value={profile.intensity} options={storyCatalog.intensities}
        onChange={(intensity) => set({ intensity })} />
      <Choice name="Ending" value={profile.ending_type} options={storyCatalog.ending_types} optional="Let the story decide"
        onChange={(value) => set({ ending_type: value || undefined })} />
      <label className="field-label">Length<select value={profile.delivery.duration_mode}
        onChange={(e) => set({ delivery: { long: true, short: true, duration_mode: e.target.value,
          ...(e.target.value === "target" ? { target_minutes: 8 } : {}) } })}>
        <option value="story_decides">Let the story decide</option><option value="target">Approximate minutes</option>
      </select></label>
      {target && <label className="field-label">Target minutes<input type="number" min={2} max={20} required
        value={profile.delivery.target_minutes ?? 8}
        onChange={(e) => set({ delivery: { ...profile.delivery, target_minutes: e.target.valueAsNumber } })} /></label>}
    </div>
    <details open={!!profile.series_id}>
      <summary>Series {profile.series_id ? `· ${profile.series_id}${profile.episode_number ? ` · episode ${profile.episode_number}` : ""}` : "· optional"}</summary>
      <div className="field-grid">
        <label className="field-label">Series ID<input value={profile.series_id || ""} maxLength={32}
          pattern="[a-z][a-z0-9_]{0,31}" placeholder="atharahwaan_musafir"
          onChange={(e) => set(e.target.value ? { series_id: e.target.value }
            : { series_id: undefined, episode_number: undefined, series_title: undefined, recurring_character_ids: undefined })} />
          <small>Lowercase letters, numbers and underscores.</small></label>
        <label className="field-label">Episode number<input type="number" min={1} max={999} disabled={!profile.series_id}
          value={profile.episode_number ?? ""}
          onChange={(e) => set({ episode_number: Number.isInteger(e.target.valueAsNumber) ? e.target.valueAsNumber : undefined })} /></label>
        <label className="field-label">Series title · YouTube playlist name<input maxLength={100} disabled={!profile.series_id}
          value={profile.series_title || ""} placeholder="अठारहवाँ मुसाफ़िर"
          onChange={(e) => set({ series_title: e.target.value || undefined })} /></label>
        <label className="field-label">Recurring character IDs · up to five
          <input value={recurring} disabled={!profile.series_id} placeholder="arjun, maya"
            onChange={(e) => setRecurring(e.target.value)} onBlur={() => {
              const ids = recurring.split(",").map((item) => item.trim()).filter(Boolean);
              set({ recurring_character_ids: ids.length ? ids : undefined });
              setRecurring(ids.join(", "));
            }} />
          <small>Comma separated. Saved when you leave the field.</small></label>
      </div>
      {profile.series_id && <p className="muted small">Recurring characters keep the name, appearance, wardrobe, voice and
        portrait saved from the first released episode of this series. Each released Long joins the series playlist.</p>}
    </details>
    <details>
      <summary>Creative direction · optional{filled ? ` · ${filled} filled` : ""}</summary>
      <div className="field-grid">
        {(Object.keys(storyTextLimits) as StoryText[]).map((key) => <label key={key} className="field-label">
          {textLabels[key]}<textarea rows={key === "premise" ? 3 : 2} maxLength={storyTextLimits[key]}
            value={profile[key] || ""} onChange={(e) => set({ [key]: e.target.value || undefined })} /></label>)}
      </div>
    </details>
    <p className="muted small">Output: a Long plus a standalone Short. Every story is held for your approval before paid
      artwork and again before release.</p>
    <label><input type="checkbox" checked={profile.originality_declared}
      onChange={(e) => set({ originality_declared: e.target.checked })} /> This story is original, or I hold the rights to
      any source material named in the rights reference.</label>
  </div>;
}
