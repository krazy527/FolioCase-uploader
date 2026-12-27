/** An episode's video style in episode.json. Mirrors src/foliocase/video/video_style.py. */
import { isVideoStyle, record, type VideoStyle } from "@/lib/channel-profile";

/** The pinned style, or null while the channel default still applies (it is pinned at the first preview). */
export function pinnedVideoStyle(episode: unknown): VideoStyle | null {
  const value = record(episode).video_style;
  return isVideoStyle(value) ? value : null;
}

/** True once an upload or an approval has started: the style then stays with the approved preview. */
export function videoStyleLocked(episode: unknown): boolean {
  const upload = record(record(episode).youtube_upload);
  return !!(upload.youtube_video_id || upload.approved_preview_sha256 || upload.short_status);
}

/** episode.json with a new style, or an error once a release has started. A change needs a new preview. */
export function updateVideoStyle(episode: unknown, style: unknown): { episode?: Record<string, unknown>; error?: string } {
  const saved = record(episode);
  if (!isVideoStyle(style)) return { error: "Choose Image, 2.5D, or Video (TakeLab)." };
  if (videoStyleLocked(saved)) {
    return { error: "This episode's release has started. Its video style is locked to the approved preview." };
  }
  const updated: Record<string, unknown> = { ...saved, video_style: style };
  if (saved.video_style === "video" && style !== "video") delete updated.takelab_preview;
  return { episode: updated };
}

export type VideoStyleReport = { title: string; lines: string[]; fallbacks: string[] };

function cutLine(name: string, value: unknown) {
  const cut = record(value);
  const modes = record(cut.modes);
  const depth = Number(modes.depth) || 0, still = Number(modes.image) || 0;
  if (!depth && !still) return null;
  const shards = Number(cut.clips_from_shards) || 0;
  return `${name}: ${depth} 2.5D shot${depth === 1 ? "" : "s"}${still ? `, ${still} still` : ""}` +
    (shards ? ` (${shards} made by parallel jobs)` : "");
}

/** What the reviewer needs from the render's video_style metadata, or null for older previews. */
export function videoStyleReport(metadata: unknown): VideoStyleReport | null {
  const report = record(record(metadata).video_style);
  if (!isVideoStyle(report.style)) return null;
  const lines = [cutLine("Long", report.long), cutLine("Short", report.short)].filter((line): line is string => !!line);
  const scene = record(record(metadata).takelab).scene_id;
  if (report.style === "video" && record(record(metadata).takelab).coverage === "long_and_short") {
    lines.unshift("TakeLab animation throughout the Long and Short");
  }
  if (report.style === "video" && typeof scene === "number") lines.unshift(`TakeLab motion in Long scene ${scene}`);
  const fallbacks = [
    ...(typeof report.fallback === "string" ? [`Whole episode: ${report.fallback}`] : []),
    ...(["long", "short"] as const).flatMap((cut) => Object.entries(record(record(report[cut]).fallbacks))
      .map(([shot, reason]) => `${shot}: ${String(reason)}`)),
  ];
  return { title: videoStyleTitles[report.style], lines, fallbacks };
}

const videoStyleTitles: Record<VideoStyle, string> = { image: "Image", "2.5d": "2.5D", video: "Video (TakeLab)" };
