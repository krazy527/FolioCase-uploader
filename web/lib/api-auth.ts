import { getServerSession } from "next-auth";
import { NextResponse } from "next/server";
import { authOptions } from "@/lib/auth";

export async function requireUser() {
  const session = await getServerSession(authOptions);
  const allowedUser = (process.env.ALLOWED_GITHUB_USER || "krazy527").toLowerCase();
  if (session?.user?.name?.toLowerCase() !== allowedUser) {
    return {
      session: null,
      response: NextResponse.json({ error: "Forbidden" }, { status: 403 }),
    };
  }
  return { session, response: null };
}

export function apiError(error: unknown) {
  const message = error instanceof Error ? error.message : "Unexpected server error";
  console.error("[mission-control]", message);
  return NextResponse.json({ error: message }, { status: 502 });
}
