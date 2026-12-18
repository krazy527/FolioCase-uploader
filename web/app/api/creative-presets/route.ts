import { NextResponse } from "next/server";
import { apiError, requireUser } from "@/lib/api-auth";
import { channelFolders } from "@/lib/channel-store";
import { presetFile, readPresets, updatePresets } from "@/lib/creative-presets";
import { putFile } from "@/lib/drive";
import { sameOrigin } from "@/lib/request-origin";

export async function GET() {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  try {
    const { state } = await channelFolders();
    const { presets, revision } = await readPresets(state);
    return NextResponse.json({ presets, revision });
  } catch (error) { return apiError(error); }
}

export async function POST(request: Request) {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  if (!sameOrigin(request)) return NextResponse.json({ error: "Forbidden origin" }, { status: 403 });
  try {
    const body = await request.json();
    const { state } = await channelFolders();
    const saved = await readPresets(state);
    if (body?.revision !== saved.revision) {
      return NextResponse.json({ error: "The preset library changed. Reload before saving." }, { status: 409 });
    }
    const presets = updatePresets(saved.presets, body);
    if (!presets) return NextResponse.json({ error: "Check the preset name, base format and required fields." }, { status: 400 });
    await putFile(state, presetFile, JSON.stringify({ schema_version: 1, presets }, null, 2), "application/json", saved.fileId);
    return NextResponse.json({ ok: true });
  } catch (error) {
    if (error instanceof SyntaxError) return NextResponse.json({ error: "Invalid preset." }, { status: 400 });
    return apiError(error);
  }
}
