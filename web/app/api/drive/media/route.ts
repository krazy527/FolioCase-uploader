import { NextRequest, NextResponse } from "next/server";
import { apiError, requireUser } from "@/lib/api-auth";
import { downloadFile } from "@/lib/drive";

export const runtime = "nodejs";

export async function GET(request: NextRequest) {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  const fileId = request.nextUrl.searchParams.get("fileId");
  if (!fileId || !/^[\w-]{10,}$/.test(fileId)) return NextResponse.json({ error: "Invalid file ID" }, { status: 400 });
  try {
    const file = await downloadFile(fileId);
    if (!file.type.startsWith("image/") && !file.type.startsWith("audio/")) {
      return NextResponse.json({ error: "Unsupported preview type" }, { status: 415 });
    }
    return new NextResponse(file.body, {
      headers: {
        "Content-Type": file.type,
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
      },
    });
  } catch (error) {
    return apiError(error);
  }
}
