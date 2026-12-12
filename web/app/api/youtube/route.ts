import { NextRequest, NextResponse } from "next/server";
import { requireUser } from "@/lib/api-auth";
import { ownChannel, channelSummary, recentVideos, channelAnalytics, ownedVideo, videoSummary, updateVideo, setThumbnail, YouTubeError } from "@/lib/youtube";

export const runtime = "nodejs";
export const maxDuration = 60;

function failure(error: unknown) {
  return NextResponse.json({ error: error instanceof YouTubeError ? error.message : "YouTube is temporarily unavailable. Please retry." }, { status: error instanceof YouTubeError ? error.status : 502 });
}

export async function GET(request: NextRequest) {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  try {
    const id = request.nextUrl.searchParams.get("videoId");
    if (id) return NextResponse.json({ video: videoSummary(await ownedVideo(id)) });
    const channel = await ownChannel();
    const [videos, analytics] = await Promise.all([recentVideos(channel, request.nextUrl.searchParams.get("pageToken") || ""), channelAnalytics(channel.id)]);
    return NextResponse.json({ channel: channelSummary(channel), ...videos, analytics, fetchedAt: new Date().toISOString() });
  } catch (error) { return failure(error); }
}

function sameOrigin(request: NextRequest) {
  const origin = request.headers.get("origin");
  const expected = process.env.NEXTAUTH_URL ? new URL(process.env.NEXTAUTH_URL).origin : request.nextUrl.origin;
  return origin === expected;
}

export async function PUT(request: NextRequest) {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  try {
    if (!sameOrigin(request)) return NextResponse.json({ error: "Forbidden origin" }, { status: 403 });
    if (!request.headers.get("content-type")?.includes("application/json")) return NextResponse.json({ error: "Expected JSON" }, { status: 415 });
    let input: unknown;
    try { input = await request.json(); } catch { return NextResponse.json({ error: "Invalid JSON" }, { status: 400 }); }
    if (!input || typeof input !== "object" || Array.isArray(input)) return NextResponse.json({ error: "Invalid edit" }, { status: 400 });
    await updateVideo(input as Record<string, unknown>);
    return NextResponse.json({ ok: true });
  } catch (error) { return failure(error); }
}

export async function POST(request: NextRequest) {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  try {
    if (!sameOrigin(request)) return NextResponse.json({ error: "Forbidden origin" }, { status: 403 });
    if (Number(request.headers.get("content-length")) > 2 * 1024 * 1024 + 16_384) return NextResponse.json({ error: "Thumbnail exceeds 2 MB" }, { status: 413 });
    const form = await request.formData();
    const file = form.get("thumbnail");
    const id = form.get("id");
    const etag = form.get("etag");
    if (!(file instanceof File) || typeof id !== "string" || typeof etag !== "string" || file.size > 2 * 1024 * 1024) return NextResponse.json({ error: "Select a JPEG/PNG thumbnail up to 2 MB" }, { status: 400 });
    await setThumbnail(id, etag, new Uint8Array(await file.arrayBuffer()), file.type);
    return NextResponse.json({ ok: true });
  } catch (error) { return failure(error); }
}
