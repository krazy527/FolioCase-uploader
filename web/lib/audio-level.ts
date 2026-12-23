import { record } from "@/lib/channel-profile";

/** Mirrors AUDIO_WARNINGS in src/foliocase/publishing/production_review.py; a web test keeps the keys equal. */
export const audioWarnings: Record<string, string> = {
  loudness_outside_range: "Loudness is outside −15 to −12 LUFS",
  true_peak_above_ceiling: "True peak is above −1 dBTP",
  clipping_risk: "The audio may clip",
  loudness_unmeasured: "Loudness could not be measured",
  heavy_limiting: "The limiter took more than 3 LU: the mix is peaky, listen before approving",
  loudness_not_mastered: "Loudness mastering failed; the cut is at its mixed level",
};

export type AudioLevel = { summary: string; warnings: string[] };

/** The preview's measured level for one cut (`media_checks` in preview.json), or null when it was not checked. */
export function audioLevel(previewManifest: unknown, cut: string): AudioLevel | null {
  const checks = record(record(record(previewManifest).media_checks)[cut]);
  if (!Array.isArray(checks.audio_warnings)) return null;
  const number = (value: unknown) => typeof value === "number" && Number.isFinite(value) ? value : null;
  const level = number(checks.integrated_lufs), peak = number(checks.true_peak_dbtp);
  const loss = number(record(checks.loudness_master).limiter_loss_lu);
  const parts = [level === null ? "Loudness unmeasured" : `${level.toFixed(1)} LUFS`,
    peak === null ? "peak unmeasured" : `true peak ${peak.toFixed(1)} dBTP`,
    ...(loss === null ? [] : [`limiter ${loss.toFixed(1)} LU`])];
  return { summary: parts.join(" · "),
    warnings: checks.audio_warnings.map((row) => audioWarnings[String(row)] ?? String(row)) };
}
