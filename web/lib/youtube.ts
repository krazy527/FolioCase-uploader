import { createHash } from "node:crypto";
import type { YouTubeVideo, YouTubeChannel, AnalyticsDay } from "@/lib/youtube-types";

const api = "https://www.googleapis.com/youtube/v3";
let cached: { token: string; expires: number; credential: string } | undefined;
let cachedAnalytics: { token: string; expires: number; credential: string } | undefined;

export class YouTubeError extends Error {
  constructor(message: string, public status = 502) { super(message); }
}

async function accessToken(analytics = false) {
  const refresh = (analytics && process.env.GOOGLE_YT_ANALYTICS_REFRESH_TOKEN) || process.env.GOOGLE_YT_REFRESH_TOKEN;
  const { GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET } = process.env;
  if (!refresh || !GOOGLE_CLIENT_ID || !GOOGLE_CLIENT_SECRET) {
    throw new YouTubeError("YouTube is not configured. Set GOOGLE_YT_REFRESH_TOKEN and matching GOOGLE_CLIENT_ID/GOOGLE_CLIENT_SECRET on the server. A Drive-only token is not sufficient.", 503);
  }
  const credential = createHash("sha256").update(`${GOOGLE_CLIENT_ID}\0${GOOGLE_CLIENT_SECRET}\0${refresh}`).digest("hex");
  const entry = analytics ? cachedAnalytics : cached;
  if (entry?.credential === credential && entry.expires > Date.now() + 60_000) return entry.token;
  const response = await fetch("https://oauth2.googleapis.com/token", {
    method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ client_id: GOOGLE_CLIENT_ID, client_secret: GOOGLE_CLIENT_SECRET, refresh_token: refresh, grant_type: "refresh_token" }),
    cache: "no-store", signal: AbortSignal.timeout(10_000),
  });
  const data = await response.json();
  if (!response.ok || typeof data.access_token !== "string") {
    throw new YouTubeError("YouTube token refresh failed. Check the matching OAuth client, token expiry/revocation, and granted YouTube scopes.", 503);
  }
  const result = { token: data.access_token as string, expires: Date.now() + Number(data.expires_in || 3600) * 1000, credential };
  if (analytics) cachedAnalytics = result; else cached = result;
  return result.token;
}

async function youtubeFetch(path: string, init: RequestInit = {}, analytics = false, upload = false) {
  const token = await accessToken(analytics);
  const base = analytics ? "https://youtubeanalytics.googleapis.com/v2" : upload ? "https://www.googleapis.com/upload/youtube/v3" : api;
  const response = await fetch(`${base}${path}`, {
    ...init, headers: { ...init.headers, Authorization: `Bearer ${token}` },
    cache: "no-store", signal: AbortSignal.timeout(15_000),
  });
  if (!response.ok) {
    const status = response.status;
    // Never forward upstream bodies: they can contain account or credential metadata.
    const hint = status === 403 ? "Enable the YouTube API and grant the required OAuth scopes. Check API quota and channel feature eligibility."
      : status === 401 ? "YouTube authorization expired or is invalid; reauthorize the server refresh token."
      : status === 412 ? "This video changed on YouTube. Reload it before saving."
      : status === 400 ? "YouTube rejected these settings. Check scheduling eligibility, title limits, and thumbnail requirements."
      : "YouTube request failed. Please retry.";
    throw new YouTubeError(hint, status === 412 ? 409 : status === 400 || status === 403 ? status : 502);
  }
  return response.json();
}

type ChannelResource = {
  id: string; snippet: { title: string }; statistics: { subscriberCount?: string; hiddenSubscriberCount?: boolean; viewCount?: string; videoCount?: string };
  contentDetails: { relatedPlaylists: { uploads: string } };
};
export type VideoResource = {
  id: string; etag: string;
  snippet: { channelId: string; title: string; description?: string; categoryId: string; tags?: string[]; defaultLanguage?: string; defaultAudioLanguage?: string; publishedAt?: string; thumbnails?: Record<string, { url: string }> };
  status: { privacyStatus: string; publishAt?: string; license?: string; embeddable?: boolean; publicStatsViewable?: boolean; selfDeclaredMadeForKids?: boolean; containsSyntheticMedia?: boolean };
  statistics?: { viewCount?: string; likeCount?: string; commentCount?: string };
};

export async function ownChannel(): Promise<ChannelResource> {
  const data = await youtubeFetch("/channels?part=snippet,statistics,contentDetails&mine=true&maxResults=50");
  const channels = (data.items || []) as ChannelResource[];
  let pinned = process.env.YOUTUBE_CHANNEL_ID;
  if (process.env.GOOGLE_DRIVE_REFRESH_TOKEN && process.env.GOOGLE_CLIENT_ID && process.env.GOOGLE_CLIENT_SECRET) {
    const [{ readChannel }, { record }] = await Promise.all([import("@/lib/channel-store"), import("@/lib/channel-profile")]);
    const { saved } = await readChannel();
    const expected = record(record(saved.data).content).expected_youtube_channel_id;
    if (typeof expected === "string" && expected) {
      if (pinned && pinned !== expected) throw new YouTubeError("YouTube channel IDs in Drive and deployment settings differ.", 409);
      pinned = expected;
    }
  }
  const channel = pinned ? channels.find((item) => item.id === pinned) : channels.length === 1 ? channels[0] : undefined;
  if (!channel) throw new YouTubeError("No matching authorized channel. Authorize the correct YouTube/Brand Account and set YOUTUBE_CHANNEL_ID if needed.", 403);
  return channel;
}

function safeThumbnail(url: string | undefined) {
  if (!url) return null;
  try { const parsed = new URL(url); return parsed.protocol === "https:" && ["i.ytimg.com", "i9.ytimg.com"].includes(parsed.hostname) ? url : null; } catch { return null; }
}

export function videoSummary(video: VideoResource): YouTubeVideo {
  return {
    id: video.id, etag: video.etag, title: video.snippet.title, description: video.snippet.description || "",
    privacy: video.status.privacyStatus, publishAt: video.status.publishAt || null, publishedAt: video.snippet.publishedAt || "",
    thumbnailUrl: safeThumbnail(video.snippet.thumbnails?.medium?.url || video.snippet.thumbnails?.default?.url),
    views: video.statistics?.viewCount || "0", likes: video.statistics?.likeCount || "0", comments: video.statistics?.commentCount || "0",
  };
}

export function channelSummary(channel: ChannelResource): YouTubeChannel {
  return { id: channel.id, title: channel.snippet.title,
    subscribers: channel.statistics.hiddenSubscriberCount ? null : channel.statistics.subscriberCount ?? null,
    views: channel.statistics.viewCount || "0", videos: channel.statistics.videoCount || "0" };
}

export async function ownedVideo(id: string, channel?: ChannelResource): Promise<VideoResource> {
  if (!/^[\w-]{11}$/.test(id)) throw new YouTubeError("Invalid YouTube video ID.", 400);
  const owner = channel || await ownChannel();
  const data = await youtubeFetch(`/videos?${new URLSearchParams({ part: "snippet,status,statistics", id })}`);
  const video = data.items?.[0] as VideoResource | undefined;
  if (!video || video.snippet.channelId !== owner.id) throw new YouTubeError("Video not found in the authorized channel.", 404);
  return video;
}

export async function recentVideos(channel: ChannelResource, pageToken: string) {
  if (pageToken.length > 512 || /[\r\n]/.test(pageToken)) throw new YouTubeError("Invalid page token.", 400);
  const params = new URLSearchParams({ part: "contentDetails", playlistId: channel.contentDetails.relatedPlaylists.uploads, maxResults: "12" });
  if (pageToken) params.set("pageToken", pageToken);
  const playlist = await youtubeFetch(`/playlistItems?${params}`);
  const ids = (playlist.items || []).map((item: { contentDetails: { videoId: string } }) => item.contentDetails.videoId);
  if (!ids.length) return { videos: [], nextPageToken: playlist.nextPageToken || null };
  const data = await youtubeFetch(`/videos?${new URLSearchParams({ part: "snippet,status,statistics", id: ids.join(",") })}`);
  const byId = new Map<string, VideoResource>((data.items || []).map((video: VideoResource) => [video.id, video]));
  return { videos: ids.flatMap((id: string) => { const video = byId.get(id); return video?.snippet.channelId === channel.id ? [videoSummary(video)] : []; }), nextPageToken: playlist.nextPageToken || null };
}

export async function channelAnalytics(channelId: string) {
  // Analytics are delayed; end yesterday and label the date window in the UI.
  const end = new Date(Date.now() - 86400_000).toISOString().slice(0, 10);
  const start = new Date(Date.now() - 28 * 86400_000).toISOString().slice(0, 10);
  try {
    const report = await youtubeFetch(`/reports?${new URLSearchParams({ ids: `channel==${channelId}`, startDate: start, endDate: end,
      metrics: "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained,subscribersLost", dimensions: "day", sort: "day" })}`, {}, true);
    const columns = (report.columnHeaders || []).map((column: { name: string }) => column.name);
    const days: AnalyticsDay[] = (report.rows || []).map((row: unknown[]) => {
      const field = (key: string) => row[columns.indexOf(key)];
      const number = (key: string) => { const value = Number(field(key)); return Number.isFinite(value) ? value : 0; };
      return { date: String(field("day")), views: number("views"), watchMinutes: number("estimatedMinutesWatched"), averageSeconds: number("averageViewDuration"), retentionPercent: number("averageViewPercentage"), subscribersGained: number("subscribersGained"), subscribersLost: number("subscribersLost") };
    });
    return { state: "ok" as const, startDate: start, endDate: end, days };
  } catch {
    return { state: "unavailable" as const, startDate: start, endDate: end, days: [], detail: "Analytics unavailable. Enable YouTube Analytics API and authorize youtube.readonly + yt-analytics.readonly for the same channel. New data may be delayed." };
  }
}

export function updatePayload(current: VideoResource, input: Record<string, unknown>, now = Date.now()) {
  if (typeof input.etag !== "string" || input.etag !== current.etag) throw new YouTubeError("Video changed or the edit is stale. Reload the video before saving.", 409);
  if (input.edit === "metadata") {
    if (typeof input.title !== "string" || !input.title.trim() || [...input.title].length > 100 || /[<>]/.test(input.title) ||
        typeof input.description !== "string" || Buffer.byteLength(input.description, "utf8") > 5000 || /[<>]/.test(input.description)) {
      throw new YouTubeError("Title must be 1-100 characters; description up to 5,000 UTF-8 bytes. Neither may contain < or >.", 400);
    }
    const snippet: Record<string, unknown> = { title: input.title.trim(), description: input.description, categoryId: current.snippet.categoryId };
    for (const key of ["tags", "defaultLanguage", "defaultAudioLanguage"] as const) {
      if (current.snippet[key] !== undefined) snippet[key] = current.snippet[key];
    }
    return { part: "snippet", body: { id: current.id, snippet } };
  }
  if (input.edit !== "visibility" || !["private", "unlisted", "public"].includes(String(input.privacy)) || typeof input.publishAt !== "string") {
    throw new YouTubeError("Invalid visibility settings.", 400);
  }
  const status: Record<string, unknown> = { privacyStatus: input.privacy };
  for (const key of ["license", "embeddable", "publicStatsViewable", "selfDeclaredMadeForKids", "containsSyntheticMedia"] as const) {
    if (current.status[key] !== undefined) status[key] = current.status[key];
  }
  if (input.publishAt) {
    const publish = Date.parse(input.publishAt);
    if (input.privacy !== "private" || !Number.isFinite(publish) || publish <= now) throw new YouTubeError("Scheduled publishing requires Private visibility and a future time.", 400);
    if (current.status.privacyStatus !== "private") throw new YouTubeError("Only an eligible private, never-published video can be scheduled. Use YouTube Studio for previously published videos.", 400);
    status.publishAt = new Date(publish).toISOString();
  }
  return { part: "status", body: { id: current.id, status } };
}

export async function updateVideo(input: Record<string, unknown>) {
  const current = await ownedVideo(String(input.id || ""));
  const update = updatePayload(current, input);
  await youtubeFetch(`/videos?part=${update.part}`, { method: "PUT", headers: { "Content-Type": "application/json", "If-Match": current.etag }, body: JSON.stringify(update.body) });
}

export async function setThumbnail(id: string, etag: string, data: Uint8Array, type: string) {
  const jpeg = type === "image/jpeg" && data[0] === 0xff && data[1] === 0xd8 && data[2] === 0xff;
  const png = type === "image/png" && Buffer.from(data.slice(0, 8)).equals(Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]));
  if (!data.length || data.length > 2 * 1024 * 1024 || (!jpeg && !png)) throw new YouTubeError("Choose a valid JPEG or PNG thumbnail up to 2 MB.", 400);
  const current = await ownedVideo(id);
  if (!etag || etag !== current.etag) throw new YouTubeError("Video changed. Reload it before uploading the thumbnail.", 409);
  await youtubeFetch(`/thumbnails/set?${new URLSearchParams({ videoId: id, uploadType: "media" })}`, {
    method: "POST", headers: { "Content-Type": type }, body: Buffer.from(data),
  }, false, true);
}
