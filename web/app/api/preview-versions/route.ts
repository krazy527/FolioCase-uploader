import { NextRequest, NextResponse } from "next/server";
import { apiError, requireUser } from "@/lib/api-auth";
import { approvalPattern, driveIdPattern } from "@/lib/episode-library";
import { readVersions, saveVersion } from "@/lib/preview-versions";
import { sameOrigin } from "@/lib/request-origin";

export const runtime = "nodejs";
export const maxDuration = 60;

export async function GET(request: NextRequest) {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  const params = request.nextUrl.searchParams;
  const id = params.get("id") || "";
  const variant = params.get("variant") || "";
  const section = params.get("section");
  if (!driveIdPattern.test(id) || (variant && !driveIdPattern.test(variant)) ||
      (section !== "buffer" && section !== "archive")) {
    return NextResponse.json({ error: "Invalid comparison request." }, { status: 400 });
  }
  try {
    const result = await readVersions(section, id, variant);
    return result ? NextResponse.json(result) :
      NextResponse.json({ error: "Saved comparison is missing, incomplete or changed." }, { status: 404 });
  } catch (error) { return apiError(error); }
}

export async function POST(request: Request) {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  if (!sameOrigin(request)) return NextResponse.json({ error: "Forbidden origin" }, { status: 403 });
  try {
    const body = await request.json();
    if (typeof body?.id !== "string" || !driveIdPattern.test(body.id) ||
        typeof body.code !== "string" || !approvalPattern.test(body.code)) {
      return NextResponse.json({ error: "Invalid preview version." }, { status: 400 });
    }
    const saved = await saveVersion(body.id, body.code);
    return saved ? NextResponse.json(saved) :
      NextResponse.json({ error: "The preview changed or a copy could not be verified. Reload before retrying." }, { status: 409 });
  } catch (error) {
    if (error instanceof SyntaxError) return NextResponse.json({ error: "Invalid request." }, { status: 400 });
    return apiError(error);
  }
}
