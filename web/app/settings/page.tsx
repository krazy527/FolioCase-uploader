"use client";

import { useState } from "react";
import { elevenLabsModels } from "@/lib/elevenlabs-model";
import { AppShell } from "@/components/app-shell";
import { Loading, Notice, PageHeader, useApi } from "@/components/ui";
import { formatDate } from "@/lib/format-date";

type SettingsData = {
  variables: Array<{ name: string; value: string }>;
  secrets: Array<{ name: string; configured: boolean; updated_at: string | null }>;
};

const variableHelp: Record<string, string> = {
  FOLIOCASE_REVIEW_REQUIRED: "Require a rendered preview before production release",
  FOLIOCASE_REVIEW_ON_VOICE_FALLBACK: "Require approval when the chosen voice changes",
  FOLIOCASE_NARRATOR_AVATAR: "Default narrator avatar mode",
  FOLIOCASE_ELEVENLABS_MODEL: "Default ElevenLabs synthesis model",
  FOLIOCASE_ELEVENLABS_NONCOMMERCIAL: "Allow the unfunded ElevenLabs key for non-commercial use",
  ELEVENLABS_VOICE_ID: "Default ElevenLabs voice ID",
  ELEVENLABS_VOICE_IDS: "Optional voice ID map used by narrator selection",
};

export default function SettingsPage() {
  const { data, error, loading, refresh, setData } = useApi<SettingsData>("/api/settings");
  const [notice, setNotice] = useState("");
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState("");
  const [secretDrafts, setSecretDrafts] = useState<Record<string, string>>({});

  async function save(name: string, value: string, isSecret: boolean) {
    setBusy(name); setNotice(""); setFailed(false);
    try {
      const response = await fetch("/api/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, value }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || `Save failed (${response.status})`);
      setNotice(isSecret ? `${name} rotated successfully. The value cannot be read back.` : `${name} updated.`);
      if (isSecret) setSecretDrafts((drafts) => ({ ...drafts, [name]: "" }));
      await refresh();
    } catch (cause) { setFailed(true); setNotice(cause instanceof Error ? cause.message : "Could not save setting"); }
    finally { setBusy(""); }
  }

  return <AppShell>
    <PageHeader eyebrow="GITHUB ACTIONS · REPOSITORY" title="Secrets & variables" detail="Manage the pipeline’s runtime configuration without exposing credentials to the browser." />
    {notice && <Notice tone={failed ? "error" : "success"}>{notice}</Notice>}
    {loading ? <Loading rows={8} /> : error ? <Notice tone="error">{error}</Notice> : data && <>
      <Notice>Secret values are write-only. GitHub never returns them; only configured status and last-updated time are shown.</Notice>
      <section className="section-block">
        <div className="section-heading"><div><div className="eyebrow">ACTIONS VARIABLES</div><h2>Runtime toggles</h2></div></div>
        <div className="settings-list panel">{data.variables.map((item) => {
          const isBoolean = ["FOLIOCASE_REVIEW_REQUIRED", "FOLIOCASE_REVIEW_ON_VOICE_FALLBACK", "FOLIOCASE_ELEVENLABS_NONCOMMERCIAL"].includes(item.name);
          const options = isBoolean ? ["false", "true"] : item.name === "FOLIOCASE_ELEVENLABS_MODEL" ? elevenLabsModels : null;
          const value = item.value || options?.[0] || "";
          function update(value: string) {
            setData((current) => current && ({ ...current, variables: current.variables.map((variable) =>
              variable.name === item.name ? { ...variable, value } : variable) }));
          }
          return <div className="setting-row" key={item.name}><div className="setting-info"><b>{item.name}</b><small>{variableHelp[item.name]}</small></div>
            <div className="setting-control">{options ? <select aria-label={variableHelp[item.name]} value={value} onChange={(event) => update(event.target.value)}>
              {!options.some((option) => option === value) && <option value={value} disabled>Unsupported saved value</option>}
              {options.map((option) => <option key={option} value={option}>{option}</option>)}
            </select> : <input aria-label={variableHelp[item.name]} value={item.value} onChange={(event) => update(event.target.value)} placeholder="Not set" />}
              <button className="button secondary compact" disabled={busy !== ""} onClick={() => void save(item.name, value, false)}>{busy === item.name ? "Saving…" : "Save"}</button></div>
          </div>;
        })}</div>
      </section>
      <section className="section-block">
        <div className="section-heading"><div><div className="eyebrow">ACTIONS SECRETS</div><h2>Credential rotation</h2></div></div>
        <div className="secret-grid">{data.secrets.map((item) => <article className="secret-card panel" key={item.name}>
          <div className="secret-heading"><div><b>{item.name}</b><small>{item.configured ? `Updated ${formatDate(item.updated_at, "date", "previously")}` : "Not configured"}</small></div><span className={`secret-state ${item.configured ? "configured" : ""}`}>{item.configured ? "Configured" : "Missing"}</span></div>
          <label className="field-label">New value<input type="password" autoComplete="new-password" value={secretDrafts[item.name] || ""} onChange={(event) => setSecretDrafts((drafts) => ({ ...drafts, [item.name]: event.target.value }))} placeholder="Enter to rotate · never displayed again" /></label>
          <button className="button secondary compact" disabled={busy !== "" || !secretDrafts[item.name]} onClick={() => void save(item.name, secretDrafts[item.name], true)}>{busy === item.name ? "Encrypting…" : "Encrypt & update"}</button>
        </article>)}</div>
      </section>
    </>}
  </AppShell>;
}
