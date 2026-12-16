import { NextRequest, NextResponse } from "next/server";
import { apiError, requireUser } from "@/lib/api-auth";
import { downloadFile } from "@/lib/drive";
import { channelMedia } from "@/lib/drive-scope";
import { mediaRange } from "@/lib/media-range";

export const runtime = "nodejs";

export async function GET(request: NextRequest) {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  const fileId = request.nextUrl.searchParams.get("fileId");
  if (!fileId || !/^[\w-]{10,}$/.test(fileId)) return NextResponse.json({ error: "Invalid file ID" }, { status: 400 });
  try {
    const metadata = await channelMedia(fileId);
    if (!metadata) return NextResponse.json({ error: "File not found in this channel." }, { status: 404 });
    const type = metadata.mimeType || "application/octet-stream";
    if (!["image/jpeg", "image/png", "image/webp", "image/gif", "video/mp4"].includes(type) && !type.startsWith("audio/")) {
      return NextResponse.json({ error: "Unsupported preview type" }, { status: 415 });
    }
    const size = Number(metadata.size);
    const partial = type.startsWith("audio/") || type === "video/mp4" || request.headers.has("range");
    const range = partial ? mediaRange(request.headers.get("range"), size) : undefined;
    if (partial && !range) return new NextResponse(null, { status: 416, headers: { "Content-Range": `bytes */${size}` } });
    if (!partial && (!Number.isSafeInteger(size) || size > 4 * 1024 * 1024)) {
      return NextResponse.json({ error: "Image preview exceeds 4 MB. Use a smaller image for inline previews." }, { status: 413 });
    }
    const file = await downloadFile(fileId, range || undefined);
    return new NextResponse(file.body, {
      status: partial ? 206 : 200,
      headers: {
        "Content-Type": type,
        "Content-Length": String(file.body.length),
        "Accept-Ranges": "bytes",
        ...(range ? { "Content-Range": `bytes ${range.start}-${range.end}/${size}` } : {}),
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
      },
    });
  } catch (error) {
    return apiError(error);
  }
}
