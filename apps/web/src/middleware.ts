import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

/**
 * Custom middleware for database-session auth.
 * The default next-auth/middleware only works with JWT sessions.
 * This checks for the session cookie and redirects to sign-in if missing.
 */
export function middleware(request: NextRequest) {
  const sessionToken =
    request.cookies.get("next-auth.session-token")?.value ||
    request.cookies.get("__Secure-next-auth.session-token")?.value;

  if (!sessionToken) {
    const signInUrl = new URL("/auth/signin", request.url);
    signInUrl.searchParams.set("callbackUrl", request.url);
    return NextResponse.redirect(signInUrl);
  }

  return NextResponse.next();
}

export const config = {
  matcher: ["/dashboard/:path*"],
};
