import { NextRequest, NextResponse } from "next/server";
import { apiError, requireUser } from "@/lib/api-auth";
import { approvalPattern, driveIdPattern, episodeDetail, episodeIndex, episodeSections, type EpisodeSection } from "@/lib/episode-library";
import { dispatchWorkflow } from "@/lib/github";
import { episodeIdPattern } from "@/lib/workflows";
import { sameOrigin } from "@/lib/request-origin";

export const runtime = "nodejs";
export const maxDuration = 30;

export async function GET(request: NextRequest) {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  try {
    const params = request.nextUrl.searchParams;
    const section = (params.get("section") || "buffer") as EpisodeSection;
    const id = params.get("id");
    const variant = params.get("variant") || "";
    if (variant && (!id || section !== "trials" || !driveIdPattern.test(variant))) {
      return NextResponse.json({ error: "Choose a saved trial render." }, { status: 400 });
    }
    const page = Number(params.get("page") || 1);
    if (!episodeSections.includes(section) || !Number.isSafeInteger(page) || page < 1 || (id && !driveIdPattern.test(id))) {
      return NextResponse.json({ error: "Invalid episode filter." }, { status: 400 });
    }
    if (id && section !== "history") {
      const result = await episodeDetail(section, id, variant);
      return result ? NextResponse.json(result) : NextResponse.json({ error: "Episode not found." }, { status: 404 });
    }
    return NextResponse.json(await episodeIndex(section, (params.get("q") || "").trim().toLocaleLowerCase().slice(0, 120), page));
  } catch (error) {
    return apiError(error);
  }
}

export async function POST(request: Request) {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  if (!sameOrigin(request)) return NextResponse.json({ error: "Forbidden origin" }, { status: 403 });
  try {
    const body = await request.json();
    if (body?.action !== "approvePreview" || typeof body.id !== "string" || !driveIdPattern.test(body.id) ||
        typeof body.code !== "string" || !approvalPattern.test(body.code)) {
      return NextResponse.json({ error: "Invalid preview approval." }, { status: 400 });
    }
    const detail = await episodeDetail("buffer", body.id);
    if (typeof detail?.episodeId !== "string" || !episodeIdPattern.test(detail.episodeId) ||
        !detail.approvals.some((option) => option.code === body.code)) {
      return NextResponse.json({ error: detail?.approvalUnavailableReason ||
        "Preview is stale or unavailable. Reload the episode and review the current preview." }, { status: 409 });
    }
    await dispatchWorkflow("m2_render_upload.yml", { episode: detail.episodeId, approve_preview: body.code });
    return NextResponse.json({ ok: true }, { status: 202 });
  } catch (error) {
    if (error instanceof SyntaxError) return NextResponse.json({ error: "Invalid approval JSON." }, { status: 400 });
    return apiError(error);
  }
}
