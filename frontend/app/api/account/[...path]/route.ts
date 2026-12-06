import { NextRequest, NextResponse } from "next/server";
import { AUTH_HEADER, CSRF_HEADER, authCookieName, authCookieOptions, clearedAuthCookie, publicError, resolveTarget, sameOrigin } from "@/lib/auth-proxy";
import { CLIENT_IP_HEADER, NEW_SESSION_HEADER, SESSION_HEADER, cookieName, cookieOptions, cookieSecure, mint, sessionSecret, trustedClientIp, verify } from "@/lib/session";

// Server-side proxy for accounts. The API key and the login session token never reach browser JavaScript: the session lives in an
// HttpOnly cookie that only this file reads, and is forwarded to the API in a header the browser cannot set.
const API_URL = process.env.GIFTBRO_API_URL ?? "http://127.0.0.1:8000";
const API_KEY = process.env.GIFTBRO_API_KEY ?? "";
const MAX_BODY = 20_000;
const NO_STORE = { "cache-control": "no-store" };

type Ctx = { params: Promise<{ path?: string[] }> };

function fail(status: number, detail: string, code: string) {
  return NextResponse.json({ detail, code }, { status, headers: NO_STORE });
}

async function handle(req: NextRequest, ctx: Ctx) {
  const { path } = await ctx.params;
  const method = req.method.toUpperCase();
  const target = resolveTarget(method, path);
  if (!target) return fail(404, "Not found.", "not_found");
  if (!API_KEY) return fail(503, "Server is not configured.", "not_configured");
  const secret = sessionSecret();
  if (!secret) return fail(503, "Server is not configured.", "not_configured");

  // CSRF layer 1: a state-changing request must come from this site. (Layer 2: the API checks the per-session CSRF token.)
  if (target.unsafe && !sameOrigin(req.headers)) return fail(403, "The request could not be verified. Reload the page and try again.", "csrf_failed");

  let payload: string | undefined;
  if (method !== "GET") {
    const raw = await req.text();
    if (raw.length > MAX_BODY) return fail(413, "Request too large.", "too_large");
    if (raw.trim()) {
      try {
        JSON.parse(raw);
      } catch {
        return fail(400, "Invalid JSON.", "invalid_json");
      }
      payload = raw;
    }
  }

  const secure = cookieSecure(req.headers.get("host"));
  const authName = authCookieName(secure);
  const session = req.cookies.get(authName)?.value;
  if (target.access === "auth" && !session && target.path !== "/auth/logout") {
    return NextResponse.json({ detail: "Please sign in to continue.", code: "unauthenticated" }, { status: 401, headers: NO_STORE });
  }

  // The anonymous session (rate-limit identity) keeps working for signed-in and signed-out visitors alike.
  const anonName = cookieName(secure);
  const presented = req.cookies.get(anonName)?.value;
  let anon = presented ?? "";
  let fresh = false;
  if (!verify(secret, presented)) {
    anon = mint(secret).token;
    fresh = true;
  }
  const forward: Record<string, string> = { "x-api-key": API_KEY, [SESSION_HEADER]: anon };
  if (payload !== undefined) forward["content-type"] = "application/json";
  if (fresh) forward[NEW_SESSION_HEADER] = "1";
  const clientIp = trustedClientIp(req.headers.get("x-forwarded-for"));
  if (clientIp) forward[CLIENT_IP_HEADER] = clientIp;
  if (session) forward[AUTH_HEADER] = session.slice(0, 200);
  const csrf = req.headers.get(CSRF_HEADER);
  if (csrf) forward[CSRF_HEADER] = csrf.slice(0, 128);
  const ua = req.headers.get("user-agent");
  if (ua) forward["user-agent"] = ua.slice(0, 200);

  // The only query string forwarded anywhere: the person's own calendar date, on calendar paths, in exactly this shape. The API ignores it
  // unless it is within a day of its own date.
  const today = req.nextUrl.searchParams.get("today");
  const query = /^\/(occasions|reminders)(\/|$)/.test(target.path) && today && /^\d{4}-\d{2}-\d{2}$/.test(today) ? `?today=${today}` : "";

  try {
    const res = await fetch(`${API_URL}${target.path}${query}`, { method, headers: forward, body: payload, signal: AbortSignal.timeout(20_000), cache: "no-store" });
    let json: unknown = null;
    if (res.status !== 204) {
      try {
        json = await res.json();
      } catch {
        json = null;
      }
    }

    let out: NextResponse;
    if (res.ok) {
      if (res.status === 204) out = new NextResponse(null, { status: 204, headers: NO_STORE });
      else if (target.path === "/auth/register" || target.path === "/auth/login") {
        // The session token goes into the HttpOnly cookie and NEVER into the response body; the page gets the CSRF token to echo back.
        const b = (json ?? {}) as { session_token?: string; max_age?: number; user?: unknown; csrf_token?: string };
        if (!b.session_token) return fail(502, "The service is unavailable. Please try again later.", "upstream_unavailable");
        out = NextResponse.json({ user: b.user, csrf_token: b.csrf_token }, { status: res.status, headers: NO_STORE });
        out.cookies.set(authName, b.session_token, authCookieOptions(secure, Number(b.max_age)));
      } else out = NextResponse.json(json, { status: res.status, headers: NO_STORE });
      if (target.path === "/auth/logout" || (target.path === "/account" && method === "DELETE")) out.cookies.set(authName, "", clearedAuthCookie(secure));
    } else {
      const e = publicError(res.status, json);
      const headers: Record<string, string> = { ...NO_STORE };
      if (e.retryAfter) headers["retry-after"] = String(e.retryAfter);
      out = NextResponse.json(e.json, { status: e.status, headers });
      // Forget the cookie only when the API says THIS SESSION is not valid. A failed sign-in attempt is also a 401 (invalid_credentials),
      // and must not sign out someone who is already signed in.
      if (res.status === 401 && session && e.json.code === "unauthenticated") out.cookies.set(authName, "", clearedAuthCookie(secure));
    }
    // Same rule as discovery: persist a freshly minted anonymous session only after a successful call.
    if (res.ok) out.cookies.set(anonName, anon, cookieOptions(secure));
    return out;
  } catch {
    return fail(502, "The service is unavailable. Please try again later.", "upstream_unavailable");
  }
}

export { handle as GET, handle as POST, handle as PUT, handle as PATCH, handle as DELETE };
