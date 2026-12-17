import { NextResponse, type NextRequest } from "next/server";

const SESSION_COOKIE = "autoinfra_session";
const API_BASE = process.env.AUTOINFRA_API_URL ?? "http://127.0.0.1:8000";
/** Renew the session when its token has less than this left (the API's default token life is 60 min),
 *  or less than half its life for short-lived tokens. */
const RENEW_WITHIN_S = 15 * 60;

type Renewed = { token: string; expiresAt: number } | null;
/** Several requests arrive with the same old token at once (page, prefetches). The API revokes the old
 *  token on refresh, so they must share one refresh rather than each try their own. */
const inflight = new Map<string, { at: number; result: Promise<Renewed> }>();

function lifetime(token: string): { iat: number; exp: number } | null {
  try {
    const part = token.split(".")[1];
    const json = JSON.parse(atob(part.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (part.length % 4)) % 4)));
    return typeof json.exp === "number" && typeof json.iat === "number" ? { iat: json.iat, exp: json.exp } : null;
  } catch {
    return null;
  }
}

async function renew(token: string): Promise<Renewed> {
  try {
    const r = await fetch(`${API_BASE}/auth/refresh`, { method: "POST", headers: { authorization: `Bearer ${token}` }, cache: "no-store" });
    if (!r.ok) return null; // too old to refresh, revoked, or API down: the pages handle it as before
    const body = (await r.json()) as { access_token: string; expires_at: string };
    return { token: body.access_token, expiresAt: Math.floor(new Date(body.expires_at).getTime() / 1000) };
  } catch {
    return null;
  }
}

function sharedRenew(token: string): Promise<Renewed> {
  const now = Date.now();
  for (const [k, v] of inflight) if (now - v.at > 120_000) inflight.delete(k);
  let entry = inflight.get(token);
  if (!entry) {
    entry = { at: now, result: renew(token) };
    inflight.set(token, entry);
  }
  return entry.result;
}

/**
 * First line of route protection: no session cookie, no app page (straight to sign-in). Whether the
 * session is still valid, and what the role may see, is checked by the API on every request and by
 * requireUser / requirePermission in the pages. The current path is passed on for "back after sign-in".
 *
 * While someone is using the app, a token close to expiry is swapped for a new one through the API's
 * POST /auth/refresh, so an active session is not cut off after one token lifetime. The API still
 * decides: it refuses refresh for revoked tokens and AUTOINFRA_SESSION_MAX_H after sign-in.
 */
export async function middleware(req: NextRequest) {
  const path = req.nextUrl.pathname + req.nextUrl.search;
  const token = req.cookies.get(SESSION_COOKIE)?.value;
  if (req.nextUrl.pathname.startsWith("/app") && !token) {
    const url = new URL("/login", req.url);
    url.searchParams.set("next", path);
    return NextResponse.redirect(url);
  }

  let renewed: Renewed = null;
  const life = token ? lifetime(token) : null;
  if (token && life && req.nextUrl.pathname.startsWith("/app")) {
    const left = life.exp - Date.now() / 1000;
    if (left > 0 && left < Math.min(RENEW_WITHIN_S, (life.exp - life.iat) / 2)) renewed = await sharedRenew(token);
  }

  const headers = new Headers(req.headers);
  headers.set("x-autoinfra-path", path);
  if (renewed) {
    req.cookies.set(SESSION_COOKIE, renewed.token); // the page rendering this request uses the new token
    headers.set("cookie", req.cookies.toString());
  }
  const res = NextResponse.next({ request: { headers } });
  if (renewed) {
    res.cookies.set(SESSION_COOKIE, renewed.token, {
      httpOnly: true, sameSite: "lax", path: "/",
      secure: req.nextUrl.protocol === "https:" || req.headers.get("x-forwarded-proto") === "https",
      maxAge: Math.max(0, renewed.expiresAt - Math.floor(Date.now() / 1000)),
    });
  }
  return res;
}

export const config = { matcher: ["/app/:path*", "/login", "/access-denied"] };
