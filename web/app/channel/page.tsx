"use client";

import Link from "next/link";
import { useRef, useState, type FormEvent } from "react";
import { AppShell } from "@/components/app-shell";
import { ChannelDictionary } from "@/components/channel-dictionary";
import { PresetEditor } from "@/components/preset-editor";
import { Loading, Notice, PageHeader, TabList, TabPanel, useApi, useTabs } from "@/components/ui";
import {
  creativeModes, futureVideoStyles, presets, releaseModes, thumbnailStyles, videoStyles, type ChannelProfile, type VideoStyle,
} from "@/lib/channel-profile";
import { enabledGenres, label, storyCatalog } from "@/lib/story-profile";

type ChannelData = { profile: ChannelProfile; revision: string };
const cadenceLabels = {
  long_interval_hours: "Hours between Long releases",
  long_lead_hours: "Long scheduling lead hours",
  short_delay_hours: "Hours before the Short release",
} as const;
const swatchLabels = { background: "Background", accent: "Accent", text: "Text" } as const;
const tabItems = [
  { id: "identity", label: "Identity" },
  { id: "content", label: "Content & YouTube" },
  { id: "fiction", label: "Fiction defaults" },
  { id: "images", label: "Images" },
  { id: "publishing", label: "Publishing" },
  { id: "voice", label: "Voice & pronunciation" },
  { id: "presets", label: "Format presets" },
];

export default function ChannelPage() {
  const { data, loading, error, refresh } = useApi<ChannelData>("/api/channel");
  const [edit, setEdit] = useState<ChannelProfile | null>(null);
  const [tags, setTags] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ text: string; failed: boolean }>();
  const [saving, setSaving] = useState(false);
  const tabs = useTabs(tabItems);
  const revealing = useRef(false);
  const profile = edit ?? data?.profile;
  const dirty = edit !== null || tags !== null;
  function update<K extends keyof ChannelProfile>(key: K, value: ChannelProfile[K]) {
    if (profile) setEdit({ ...profile, [key]: value });
  }

  // Required fields can sit in a hidden tab; open the first invalid one so the browser can show its message.
  function revealInvalid(event: FormEvent<HTMLFormElement>) {
    const field = event.target as HTMLInputElement;
    const panel = field.closest<HTMLElement>("[data-tab]")?.dataset.tab;
    if (!panel || panel === tabs.active || revealing.current) return;
    revealing.current = true;
    tabs.select(panel);
    window.setTimeout(() => { revealing.current = false; field.reportValidity(); }, 0);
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
    {loading ? <Loading /> : profile && <>
      <TabList items={tabItems} tabs={tabs} label="Channel settings sections" />
      <form className="channel-form" onSubmit={save} onInvalidCapture={revealInvalid} hidden={tabs.active === "presets"}>
        <TabPanel id="identity" tabs={tabs}><div className="portal-grid">
          <section className="panel form-panel">
            <div className="panel-heading"><div><h2>Channel identity</h2><p>Name, taglines and narration language used across titles and artwork.</p></div></div>
            <div className="portal-preview" style={{ background: profile.palette.background, color: profile.palette.text, borderColor: profile.palette.accent }}>
              <span style={{ background: profile.palette.accent }} /><div><strong>{profile.channel_name || "Channel name"}</strong><small>{profile.tagline}</small></div>
            </div>
            <label className="field-label">Channel name<input value={profile.channel_name} required maxLength={50} onChange={(e) => update("channel_name", e.target.value)} /></label>
            <label className="field-label">Tagline<input value={profile.tagline} maxLength={240} onChange={(e) => update("tagline", e.target.value)} /></label>
            <label className="field-label">Hindi tagline<input value={profile.tagline_hi} maxLength={240} onChange={(e) => update("tagline_hi", e.target.value)} /></label>
            <label className="field-label">Narration language<input value={profile.language} required maxLength={40} onChange={(e) => update("language", e.target.value)} /></label>
          </section>
          <section className="panel form-panel">
            <div className="panel-heading"><div><h2>Appearance</h2><p>Video palette and the portal theme.</p></div></div>
            <div className="swatch-row">{(["background", "accent", "text"] as const).map((role) => <label key={role} className="field-label">{swatchLabels[role]}
              <input type="color" value={profile.palette[role]} onChange={(e) => update("palette", { ...profile.palette, [role]: e.target.value })} />
            </label>)}</div>
            <div className="portal-fields">
              <label className="field-label">Portal theme<select value={profile.portal.theme} onChange={(e) => update("portal", { ...profile.portal, theme: e.target.value })}><option value="graphite">Graphite</option><option value="midnight">Midnight</option><option value="warm">Warm charcoal</option></select></label>
              <label className="field-label">Portal accent<input type="color" value={profile.portal.accent} onChange={(e) => update("portal", { ...profile.portal, accent: e.target.value })} /></label>
            </div>
          </section>
        </div></TabPanel>
        <TabPanel id="content" tabs={tabs}><div className="portal-grid">
          <section className="panel form-panel">
            <div className="panel-heading"><div><h2>Content defaults</h2><p>Add final narration or a writing brief from the queue. Factual explainers also need a source excerpt.</p></div></div>
            <label className="field-label">Creative mode<select value={profile.content.creative_mode}
              onChange={(e) => update("content", { ...profile.content, creative_mode: e.target.value as typeof profile.content.creative_mode })}>
              {Object.entries(creativeModes).map(([key, title]) => <option key={key} value={key}>{title}</option>)}
            </select><small>Publishing approval stays as set in Publishing; no mode skips a required review.</small></label>
            <label className="field-label">Default format<select value={profile.content.preset} onChange={(e) => update("content", { ...profile.content, preset: e.target.value, made_for_kids: e.target.value === "kids_story" || profile.content.made_for_kids })}>
              {Object.entries(presets).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select></label>
            <label className="field-label">Default tags<textarea rows={3} value={tags ?? profile.content.default_tags.join(", ")} onChange={(e) => setTags(e.target.value)} placeholder="Separate tags with commas or new lines" /></label>
            <label className="field-label">Minimum authored Long duration in seconds<input type="number" min={10} max={480} required value={profile.content.authored_min_seconds} onChange={(e) => update("content", { ...profile.content, authored_min_seconds: e.target.valueAsNumber })} /></label>
            <label className="check-field"><input type="checkbox" checked={profile.content.made_for_kids} onChange={(e) => update("content", { ...profile.content, made_for_kids: e.target.checked })} /> Declare new episodes Made for Kids</label>
          </section>
          <section className="panel form-panel">
            <div className="panel-heading"><div><h2>YouTube</h2><p>Metadata sent with every upload. M3 refuses to upload to a different channel ID.</p></div></div>
            <div className="portal-fields">
              <label className="field-label">YouTube language<input required value={profile.content.youtube_language} onChange={(e) => update("content", { ...profile.content, youtube_language: e.target.value })} /></label>
              <label className="field-label">YouTube category ID<input required value={profile.content.youtube_category_id} inputMode="numeric" onChange={(e) => update("content", { ...profile.content, youtube_category_id: e.target.value })} /></label>
            </div>
            <label className="field-label">Thumbnail layout<select value={profile.content.thumbnail_style}
              onChange={(e) => update("content", { ...profile.content, thumbnail_style: e.target.value })}>
              <option value="auto">Rotate · a different layout from the last three uploads</option>
              {Object.entries(thumbnailStyles).map(([key, title]) => <option key={key} value={key}>{title}</option>)}
            </select><small>The thumbnail shows one short line in the video’s language (Hindi for Hindi videos), not the full title.</small></label>
            <label className="field-label">Expected YouTube channel ID<input value={profile.content.expected_youtube_channel_id} placeholder="UC…" onChange={(e) => update("content", { ...profile.content, expected_youtube_channel_id: e.target.value.trim() })} /></label>
            <label className="check-field"><input type="checkbox" checked={profile.content.lock_shots_after_preview}
              onChange={(e) => update("content", { ...profile.content, lock_shots_after_preview: e.target.checked })} />
              Lock every scene’s shots after the first Drive Preview</label>
            <p className="muted small">Later renders and artwork refreshes keep the previewed cuts and images. Unlock a scene in Buffer to change it.</p>
            <label className="check-field"><input type="checkbox" checked={profile.content.link_short_to_long}
              onChange={(e) => update("content", { ...profile.content, link_short_to_long: e.target.checked })} />
              Add the full episode’s link to every Short’s description</label>
            <p className="muted small">Series Shorts always link to their Long, and a later series Long links to the previous episode.</p>
          </section>
        </div></TabPanel>
        <TabPanel id="fiction" tabs={tabs}>
          <section className="panel form-panel narrow-panel">
            <div className="panel-heading"><div><h2>Fiction defaults</h2><p>Used when an episode does not set its own story profile.</p></div></div>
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
            <label className="check-field"><input type="checkbox" checked={profile.content.cast_approval}
              onChange={(e) => update("content", { ...profile.content, cast_approval: e.target.checked })} />
              Approve character portraits in Buffer → Cast before M1 draws scene art</label>
            <p className="muted small">M1 first draws only the portraits and waits. A retake draws a new portrait for one character.
              Series portraits approved in an earlier episode are reused without asking again.</p>
            <label className="check-field"><input type="checkbox" checked={profile.content.narrator_avatar_fiction}
              onChange={(e) => update("content", { ...profile.content, narrator_avatar_fiction: e.target.checked })} />
              Show the narrator portrait in fiction episodes</label>
            <p className="muted small">Off by default: a modern presenter breaks a period story. Book episodes keep the portrait.</p>
          </section>
        </TabPanel>
        <TabPanel id="images" tabs={tabs}><div className="portal-grid">
          <section className="panel form-panel">
            <div className="panel-heading"><div><h2>Image budget</h2><p>All scenes share one budget. Busy scenes can use spare images from quieter scenes.</p></div></div>
            <label className="field-label">Long image budget
              <select value={profile.content.max_long_images === "auto" ? "auto" : "custom"}
                onChange={(e) => update("content", { ...profile.content, max_long_images: e.target.value === "auto" ? "auto" : 60 })}>
                <option value="auto">Automatic · scene count × 5</option>
                <option value="custom">Custom episode budget</option>
              </select>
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
            <div className="panel-heading"><div><h2>Video style</h2><p>How each episode’s pictures move. Buffer can change one episode before its first preview.</p></div></div>
            {([["video_style_books", "Book episodes"], ["video_style_fiction", "Fiction episodes (Story Bible)"]] as const).map(([key, title]) =>
              <label key={key} className="field-label">{title}<select value={profile.content[key]}
                onChange={(e) => update("content", { ...profile.content, [key]: e.target.value as VideoStyle })}>
                {Object.entries(videoStyles).map(([value, name]) => <option key={value} value={value}>{name}</option>)}
                {Object.entries(futureVideoStyles).map(([value, name]) => <option key={value} value={value} disabled>{name}</option>)}
              </select></label>)}
            <p className="muted small">The style is saved into each episode at its first preview, so changing it here never invalidates an
              approved preview. Episodes that already had a preview keep still images. 2.5D needs no new artwork: it separates each picture
              into depth layers. Labels, captions, the narrator portrait and all sound stay the same.</p>
          </section>
          <section className="panel form-panel">
            <div className="panel-heading"><div><h2>Image style</h2><p>Appended to every image prompt for a consistent channel look.</p></div></div>
            <label className="field-label">Image style guidance<textarea value={profile.visual_style_suffix} maxLength={2000} rows={6} onChange={(e) => update("visual_style_suffix", e.target.value)} /></label>
          </section>
        </div></TabPanel>
        <TabPanel id="publishing" tabs={tabs}>
          <section className="panel form-panel narrow-panel">
            <div className="panel-heading"><div><h2>Publishing cadence</h2><p>Authored and Made for Kids episodes go through preview approval.</p></div></div>
            <label className="field-label">Release mode<select value={profile.content.publication_mode} onChange={(e) => update("content", { ...profile.content, publication_mode: e.target.value })}>
              {Object.entries(releaseModes).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select></label>
            <div className="field-grid three">{Object.entries(cadenceLabels).map(([key, label]) => {
              const field = key as keyof typeof cadenceLabels;
              return <label key={key} className="field-label">{label}<input type="number" min={1} max={720} step="any" required value={profile.publishing[field]} onChange={(e) => update("publishing", { ...profile.publishing, [field]: e.target.valueAsNumber })} /></label>;
            })}</div>
            <div className="portal-fields">
              <label className="field-label">Time zone<input required value={profile.publishing.slot_timezone} placeholder="Asia/Kolkata" onChange={(e) => update("publishing", { ...profile.publishing, slot_timezone: e.target.value })} /></label>
              <label className="field-label">Local release time<input type="time" value={profile.publishing.slot_local_time} onChange={(e) => update("publishing", { ...profile.publishing, slot_local_time: e.target.value })} /></label>
            </div>
          </section>
        </TabPanel>
        <TabPanel id="voice" tabs={tabs}><div className="portal-grid">
          <section className="panel form-panel">
            <div className="panel-heading"><div><h2>Narrator voice</h2><p>Edge TTS voice used when no provider voice is set.</p></div></div>
            <label className="field-label">Edge narrator voice ID<input value={profile.voice.voice_id} required onChange={(e) => update("voice", { ...profile.voice, voice_id: e.target.value })} /></label>
            <div className="portal-fields">
              <label className="field-label">Speaking rate<input value={profile.voice.rate} required placeholder="+4%" onChange={(e) => update("voice", { ...profile.voice, rate: e.target.value })} /></label>
              <label className="field-label">Pitch<input value={profile.voice.pitch} required placeholder="-2Hz" onChange={(e) => update("voice", { ...profile.voice, pitch: e.target.value })} /></label>
            </div>
          </section>
          <section className="panel form-panel">
            <ChannelDictionary language={profile.content.youtube_language} rows={profile.content.pronunciation_dictionary}
              onChange={(pronunciation_dictionary) => update("content", { ...profile.content, pronunciation_dictionary })} />
          </section>
        </div></TabPanel>
        <div className="save-bar" role="region" aria-label="Save channel settings">
          <span className={`status ${dirty ? "dirty" : ""}`}>{saving ? "Saving to Drive…" : dirty ? "Unsaved changes" : "All changes saved"}</span>
          <button type="button" className="button secondary" disabled={saving} onClick={() => { setEdit(null); setTags(null); void refresh(); }}>{dirty ? "Discard changes" : "Reload from Drive"}</button>
          <button className="button primary" disabled={saving || !dirty}>{saving ? "Saving…" : "Save channel settings"}</button>
        </div>
      </form>
      <TabPanel id="presets" tabs={tabs}><PresetEditor /></TabPanel>
    </>}
  </AppShell>;
}
