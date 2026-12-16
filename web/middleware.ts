import { NextResponse, type NextRequest } from "next/server";

const SESSION_COOKIE = "autoinfra_session";

/**
 * First line of route protection: no session cookie, no app page (straight to sign-in). Whether the
 * session is still valid, and what the role may see, is checked by the API on every request and by
 * requireUser / requirePermission in the pages. The current path is passed on for "back after sign-in".
 */
export function middleware(req: NextRequest) {
  const path = req.nextUrl.pathname + req.nextUrl.search;
  if (req.nextUrl.pathname.startsWith("/app") && !req.cookies.get(SESSION_COOKIE)) {
    const url = new URL("/login", req.url);
    url.searchParams.set("next", path);
    return NextResponse.redirect(url);
  }
  const headers = new Headers(req.headers);
  headers.set("x-autoinfra-path", path);
  return NextResponse.next({ request: { headers } });
}

export const config = { matcher: ["/app/:path*", "/login", "/access-denied"] };
