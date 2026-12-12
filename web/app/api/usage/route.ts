import { NextResponse } from "next/server";
import { requireUser } from "@/lib/api-auth";
import { providerUsage } from "@/lib/provider-usage";

export const runtime = "nodejs";
export const maxDuration = 30;

export async function GET() {
  const auth = await requireUser();
  if (auth.response) return auth.response;
  const providers = await providerUsage();
  return NextResponse.json({ fetchedAt: new Date().toISOString(), providers }, { headers: { "Cache-Control": "private, no-store" } });
}
