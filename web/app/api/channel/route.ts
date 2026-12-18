import { NextResponse } from "next/server";
import { apiError, requireUser } from "@/lib/api-auth";
import { addPronunciation, InvalidProfile, mergeProfile, viewProfile } from "@/lib/channel-profile";
import { readChannel } from "@/lib/channel-store";
import { putFile } from "@/lib/drive";
import { sameOrigin } from "@/lib/request-origin";

export const runtime = "nodejs";

export async function GET() {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  try {
    const { saved, revision } = await readChannel();
    return NextResponse.json({ profile: viewProfile(saved.data), revision, user: auth.session?.user?.name });
  } catch (error) {
    return apiError(error);
  }
}

export async function PUT(request: Request) {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  if (!sameOrigin(request)) return NextResponse.json({ error: "Forbidden origin" }, { status: 403 });
  try {
    const raw = await request.text();
    if (raw.length > 48_000) return NextResponse.json({ error: "Profile exceeds the size limit." }, { status: 413 });
    const body = JSON.parse(raw);
    const { state, saved, revision } = await readChannel();
    if (body?.revision !== revision) return NextResponse.json({ error: "Channel settings changed in Drive. Reload before saving." }, { status: 409 });
    const updated = Object.hasOwn(body, "addPronunciation")
      ? addPronunciation(saved.data, body.addPronunciation)
      : mergeProfile(saved.data, body.profile);
    await putFile(state, "brand.json", JSON.stringify(updated, null, 2), "application/json", saved.id);
    return NextResponse.json({ ok: true, profile: viewProfile(updated) });
  } catch (error) {
    if (error instanceof InvalidProfile || error instanceof SyntaxError) {
      return NextResponse.json({ error: error instanceof InvalidProfile ? error.message : "Invalid channel settings JSON." }, { status: 400 });
    }
    return apiError(error);
  }
}
