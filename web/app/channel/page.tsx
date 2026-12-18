"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { AppShell } from "@/components/app-shell";
import { ChannelDictionary } from "@/components/channel-dictionary";
import { PresetEditor } from "@/components/preset-editor";
import { Loading, Notice, PageHeader, useApi } from "@/components/ui";
import { presets, releaseModes, type ChannelProfile } from "@/lib/channel-profile";
import { enabledGenres, label, storyCatalog } from "@/lib/story-profile";

type ChannelData = { profile: ChannelProfile; revision: string };
const cadenceLabels = {
  long_interval_hours: "Hours between Long releases",
  long_lead_hours: "Long scheduling lead hours",
  short_delay_hours: "Hours before the Short release",
} as const;

export default function ChannelPage() {
  const { data, loading, error, refresh } = useApi<ChannelData>("/api/channel");
  const [edit, setEdit] = useState<ChannelProfile | null>(null);
  const [tags, setTags] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ text: string; failed: boolean }>();
  const [saving, setSaving] = useState(false);
  const profile = edit ?? data?.profile;
  function update<K extends keyof ChannelProfile>(key: K, value: ChannelProfile[K]) {
    if (profile) setEdit({ ...profile, [key]: value });
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!data || !profile) return;
    setSaving(true);
    setNotice(undefined);
    try {
      const response = await fetch("/api/channel", {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ revision: data.revision, profile: {
          ...profile, content: { ...profile.content, default_tags: tags === null ? profile.content.default_tags : tags.split(/[,\n]/).map((tag) => tag.trim()).filter(Boolean) },
        } }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Channel settings could not be saved.");
      await refresh();
      setEdit(null);
      setTags(null);
      window.dispatchEvent(new Event("channel-profile-updated"));
      setNotice({ text: "Channel settings saved to Drive.", failed: false });
    } catch (cause) {
      setNotice({ text: cause instanceof Error ? cause.message : "Could not save channel settings.", failed: true });
    } finally { setSaving(false); }
  }

  return <AppShell>
    <PageHeader eyebrow="WORKSPACE" title="Channel settings" detail="Manage channel branding, content defaults and release cadence in Drive."
      action={<Link href="/settings" className="button secondary">Actions credentials</Link>} />
    {notice && <Notice tone={notice.failed ? "error" : "success"}>{notice.text}</Notice>}
    {error && <Notice tone="error">{error}</Notice>}
    {loading ? <Loading /> : profile && <form className="channel-form" onSubmit={save}>
      <div className="portal-grid">
        <section className="panel form-panel">
          <h2>Identity & appearance</h2>
          <div className="portal-preview" style={{ background: profile.palette.background, color: profile.palette.text, borderColor: profile.palette.accent }}>
            <span style={{ background: profile.palette.accent }} /><div><strong>{profile.channel_name || "Channel name"}</strong><small>{profile.tagline}</small></div>
          </div>
          <label className="field-label">Channel name<input value={profile.channel_name} required maxLength={50} onChange={(e) => update("channel_name", e.target.value)} /></label>
          <label className="field-label">Tagline<input value={profile.tagline} maxLength={240} onChange={(e) => update("tagline", e.target.value)} /></label>
          <label className="field-label">Hindi tagline<input value={profile.tagline_hi} maxLength={240} onChange={(e) => update("tagline_hi", e.target.value)} /></label>
          <label className="field-label">Narration language<input value={profile.language} required maxLength={40} onChange={(e) => update("language", e.target.value)} /></label>
          <div className="swatch-row">{(["background", "accent", "text"] as const).map((role) => <label key={role} className="field-label">{role}
            <input type="color" value={profile.palette[role]} onChange={(e) => update("palette", { ...profile.palette, [role]: e.target.value })} />
          </label>)}</div>
          <div className="portal-fields">
            <label className="field-label">Portal theme<select value={profile.portal.theme} onChange={(e) => update("portal", { ...profile.portal, theme: e.target.value })}><option value="graphite">Graphite</option><option value="midnight">Midnight</option><option value="warm">Warm charcoal</option></select></label>
            <label className="field-label">Portal accent<input type="color" value={profile.portal.accent} onChange={(e) => update("portal", { ...profile.portal, accent: e.target.value })} /></label>
          </div>
        </section>
        <section className="panel form-panel">
          <h2>Content & YouTube</h2>
          <label className="field-label">Default format<select value={profile.content.preset} onChange={(e) => update("content", { ...profile.content, preset: e.target.value, made_for_kids: e.target.value === "kids_story" || profile.content.made_for_kids })}>
            {Object.entries(presets).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select></label>
          <p className="muted small">Add final narration or a writing brief from the queue. Factual explainers also need a source excerpt.</p>
          <label className="field-label">Default fiction genre<select value={profile.content.story_genre}
            onChange={(e) => update("content", { ...profile.content, story_genre: e.target.value })}>
            <option value="">Mixed fiction · choose per episode</option>
            {enabledGenres().map(([key, genre]) => <option key={key} value={key}>{genre.label}</option>)}
          </select></label>
          <div className="portal-fields">
            <label className="field-label">Default story tone<select value={profile.content.story_tone}
              onChange={(e) => update("content", { ...profile.content, story_tone: e.target.value })}>
              {storyCatalog.tones.map((tone) => <option key={tone} value={tone}>{label(tone)}</option>)}
            </select></label>
            <label className="field-label">Default story audience<select value={profile.content.story_audience}
              onChange={(e) => update("content", { ...profile.content, story_audience: e.target.value })}>
              {storyCatalog.audience_profiles.map((row) => <option key={row} value={row}>{label(row)}</option>)}
            </select></label>
          </div>
          <label className="field-label">Default tags<textarea rows={3} value={tags ?? profile.content.default_tags.join(", ")} onChange={(e) => setTags(e.target.value)} placeholder="Separate tags with commas or new lines" /></label>
          <div className="portal-fields">
            <label className="field-label">YouTube language<input required value={profile.content.youtube_language} onChange={(e) => update("content", { ...profile.content, youtube_language: e.target.value })} /></label>
            <label className="field-label">YouTube category ID<input required value={profile.content.youtube_category_id} inputMode="numeric" onChange={(e) => update("content", { ...profile.content, youtube_category_id: e.target.value })} /></label>
          </div>
          <label className="field-label">Expected YouTube channel ID<input value={profile.content.expected_youtube_channel_id} placeholder="UC…" onChange={(e) => update("content", { ...profile.content, expected_youtube_channel_id: e.target.value.trim() })} /></label>
          <label className="check-field"><input type="checkbox" checked={profile.content.made_for_kids} onChange={(e) => update("content", { ...profile.content, made_for_kids: e.target.checked })} /> Declare new episodes Made for Kids</label>
          <label className="field-label">Minimum authored Long duration in seconds<input type="number" min={10} max={480} required value={profile.content.authored_min_seconds} onChange={(e) => update("content", { ...profile.content, authored_min_seconds: e.target.valueAsNumber })} /></label>
          <label className="field-label">Long image budget
            <select value={profile.content.max_long_images === "auto" ? "auto" : "custom"}
              onChange={(e) => update("content", { ...profile.content, max_long_images: e.target.value === "auto" ? "auto" : 60 })}>
              <option value="auto">Automatic · scene count × 5</option>
              <option value="custom">Custom episode budget</option>
            </select>
            <small>All scenes share one budget. Busy scenes can use spare images from quieter scenes.</small>
          </label>
          {profile.content.max_long_images !== "auto" && <label className="field-label">Base images per episode
            <input type="number" min={1} max={120} required value={profile.content.max_long_images}
              onChange={(e) => update("content", { ...profile.content, max_long_images: e.target.valueAsNumber })} />
          </label>}
          <label className="field-label">Extra images when needed
            <select value={profile.content.image_headroom_percent}
              onChange={(e) => update("content", { ...profile.content, image_headroom_percent: Number(e.target.value) })}>
              {[0, 10, 15, 20].map(percent => <option key={percent} value={percent}>{percent}%</option>)}
            </select>
            <small>{profile.content.max_long_images === "auto" ? "For 12 scenes" : "Per episode"} · up to {Math.floor(
              (profile.content.max_long_images === "auto" ? 60 : profile.content.max_long_images) *
              (100 + profile.content.image_headroom_percent) / 100)} unique images including headroom. Repeat cuts are free.</small>
          </label>
        </section>
        <section className="panel form-panel">
          <h2>Publishing cadence</h2>
          <label className="field-label">Release mode<select value={profile.content.publication_mode} onChange={(e) => update("content", { ...profile.content, publication_mode: e.target.value })}>
            {Object.entries(releaseModes).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select></label>
          <p className="muted small">Authored and Made for Kids episodes go through preview approval.</p>
          <div className="portal-fields">{Object.entries(cadenceLabels).map(([key, label]) => {
            const field = key as keyof typeof cadenceLabels;
            return <label key={key} className="field-label">{label}<input type="number" min={1} max={720} step="any" required value={profile.publishing[field]} onChange={(e) => update("publishing", { ...profile.publishing, [field]: e.target.valueAsNumber })} /></label>;
          })}</div>
          <div className="portal-fields">
            <label className="field-label">Time zone<input required value={profile.publishing.slot_timezone} placeholder="Asia/Kolkata" onChange={(e) => update("publishing", { ...profile.publishing, slot_timezone: e.target.value })} /></label>
            <label className="field-label">Local release time<input type="time" value={profile.publishing.slot_local_time} onChange={(e) => update("publishing", { ...profile.publishing, slot_local_time: e.target.value })} /></label>
          </div>
        </section>
        <section className="panel form-panel">
          <h2>Voice & art</h2>
          <label className="field-label">Edge narrator voice ID<input value={profile.voice.voice_id} required onChange={(e) => update("voice", { ...profile.voice, voice_id: e.target.value })} /></label>
          <div className="portal-fields">
            <label className="field-label">Speaking rate<input value={profile.voice.rate} required placeholder="+4%" onChange={(e) => update("voice", { ...profile.voice, rate: e.target.value })} /></label>
            <label className="field-label">Pitch<input value={profile.voice.pitch} required placeholder="-2Hz" onChange={(e) => update("voice", { ...profile.voice, pitch: e.target.value })} /></label>
          </div>
          <ChannelDictionary language={profile.content.youtube_language} rows={profile.content.pronunciation_dictionary}
            onChange={(pronunciation_dictionary) => update("content", { ...profile.content, pronunciation_dictionary })} />
          <label className="field-label">Image style guidance<textarea value={profile.visual_style_suffix} maxLength={2000} rows={4} onChange={(e) => update("visual_style_suffix", e.target.value)} /></label>
        </section>
      </div>
      <div className="portal-save"><button type="button" className="button secondary" disabled={saving} onClick={() => { setEdit(null); setTags(null); void refresh(); }}>Reload from Drive</button>
        <button className="button primary" disabled={saving || (!edit && tags === null)}>{saving ? "Saving…" : "Save channel settings"}</button></div>
    </form>}
    {profile && <PresetEditor />}
  </AppShell>;
}
