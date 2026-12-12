import { getToken } from "next-auth/jwt";
import { NextRequest, NextResponse } from "next/server";

const allowedUser = (process.env.ALLOWED_GITHUB_USER || "krazy527").toLowerCase();

export async function middleware(request: NextRequest) {
  const token = await getToken({ req: request });
  if (token?.login?.toString().toLowerCase() !== allowedUser) {
    if (token || request.nextUrl.pathname.startsWith("/api/")) {
      return NextResponse.json({ error: "Forbidden" }, { status: 403 });
    }
    const login = new URL("/login", request.url);
    login.searchParams.set("callbackUrl", request.nextUrl.pathname);
    return NextResponse.redirect(login);
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!login|api/auth|_next/static|_next/image|favicon.ico).*)"],
};
