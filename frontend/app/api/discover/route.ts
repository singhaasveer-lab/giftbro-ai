import { NextRequest, NextResponse } from "next/server";
import { AUTH_HEADER, CSRF_HEADER, authCookieName, clearedAuthCookie, publicError, sameOrigin } from "@/lib/auth-proxy";
import { plausibleResetAt } from "@/lib/rate-limit";
import { CLIENT_IP_HEADER, NEW_SESSION_HEADER, SESSION_HEADER, cookieName, cookieOptions, cookieSecure, mint, sessionSecret, trustedClientIp, verify } from "@/lib/session";

// Server-side proxy for conversational discovery. The API key stays on the server; the browser only ever
// sees the conversation id (an unguessable capability token) and the results.
const API_URL = process.env.GIFTBRO_API_URL ?? "http://127.0.0.1:8000";
const API_KEY = process.env.GIFTBRO_API_KEY ?? "";
const MAX_BODY = 6_000;
const ID = /^[A-Za-z0-9_-]{20,64}$/;
const IDEA_ID = /^[a-f0-9]{12}$/;
const RECIPIENT_ID = /^[A-Za-z0-9_-]{1,64}$/;
// Recipient intelligence: choosing a saved recipient profile. These need a signed-in account; the API verifies it (and the recipient's
// ownership) itself from the login token this server forwards. The browser never sends an account id: only WHICH of its own recipients.
const PROFILE_OPS = ["profile_preview", "profile_apply", "profile_remove"];
// Gift memory: reviewing and approving preferences learned from the conversation. Same rules as the profile operations (a signed-in
// account, same-origin, the CSRF token). The recipient is never sent: it is the one chosen for the conversation.
const MEMORY_OPS = ["memory_candidates", "memory_save", "memory_dismiss"];
const MEMORY_KINDS = ["likes", "dislikes", "style", "owns"];
const CANDIDATE_ID = /^[a-f0-9]{12}$/;

// Gift Bundler, Gift Studio, and saving from a chat. Bundler and Studio work without an account (the caller supplies the details); naming one of the
// person's own recipients (recipient_id) needs a login, which the API verifies along with ownership, consent and the CSRF token. Only the fields
// listed here are forwarded, with their types enforced; nothing the browser sends can name an account.
const TOOL_OPS: Record<string, { path: (cid: string) => string; needsCid?: boolean; accountOnly?: boolean }> = {
  bundler_build: { path: () => "/discover/bundler/build" },
  bundler_replace: { path: () => "/discover/bundler/replace" },
  studio_concept: { path: () => "/discover/studio/concept" },
  studio_message: { path: () => "/discover/studio/message" },
  bundle_from_chat: { path: (c) => `/discover/conversations/${c}/bundle`, needsCid: true },
  idea_save: { path: (c) => `/discover/conversations/${c}/wishlist`, needsCid: true, accountOnly: true },
  repeat_ack: { path: (c) => `/discover/conversations/${c}/repeat-ack`, needsCid: true, accountOnly: true },
  plan_occasion: { path: (c) => `/discover/conversations/${c}/occasion`, needsCid: true, accountOnly: true },
};
const NUMS = ["budget", "size", "variant", "index", "step"];
const STRS = ["occasion", "relationship", "name", "sender", "theme", "kind", "tone", "recipient_id", "priority", "note"];
const LISTS = ["interests", "styles", "exclusions", "details"];

function toolPayload(body: Json): Json {
  const out: Json = {};
  for (const k of NUMS) if (typeof body[k] === "number" && Number.isFinite(body[k])) out[k] = Math.round(body[k] as number);
  for (const k of STRS) if (typeof body[k] === "string" && (body[k] as string).trim()) out[k] = (body[k] as string).trim().slice(0, k === "note" ? 500 : 80);
  for (const k of LISTS) if (Array.isArray(body[k])) out[k] = (body[k] as unknown[]).filter((x): x is string => typeof x === "string").map((x) => x.slice(0, 80)).slice(0, 12);
  if (typeof body.use_wishlist === "boolean") out.use_wishlist = body.use_wishlist;
  if (typeof body.use_profile === "boolean") out.use_profile = body.use_profile;
  if (typeof body.occasion_id === "string" && RECIPIENT_ID.test(body.occasion_id)) out.occasion_id = body.occasion_id;
  if (typeof body.today === "string" && /^\d{4}-\d{2}-\d{2}$/.test(body.today)) out.today = body.today;
  if (typeof body.idea_id === "string" && IDEA_ID.test(body.idea_id)) out.idea_id = body.idea_id;
  if (Array.isArray(body.current)) {
    out.current = (body.current as unknown[]).slice(0, 12).map((c) => {
      const r = (typeof c === "object" && c ? c : {}) as Json;
      return { title: String(r.title ?? "").slice(0, 120), category: typeof r.category === "string" ? r.category.slice(0, 60) : null, allocation_minor: Math.max(0, Math.round(Number(r.allocation_minor) || 0)) };
    });
  }
  return out;
}

type Json = Record<string, unknown>;

function bad(detail: string, status = 400) {
  return NextResponse.json({ detail }, { status });
}

/** Lightweight availability check for the UI (drives the sculpture error state). Reveals nothing but up/down. */
export async function GET() {
  try {
    const res = await fetch(`${API_URL}/health`, { signal: AbortSignal.timeout(4_000), cache: "no-store" });
    return NextResponse.json({ available: res.ok }, { headers: { "cache-control": "no-store" } });
  } catch {
    return NextResponse.json({ available: false }, { headers: { "cache-control": "no-store" } });
  }
}

// Customer-facing text for rate limiting. No limit or budget value is ever sent to the browser, only `retry_after` seconds.
const RATE_LIMITED = "You're making requests a little too quickly. Please wait before trying again.";
const DAILY_LIMIT = "You've reached your daily GiftBro AI limit. Your allowance will reset at the displayed time.";
const UNAVAILABLE = "GiftBro's assistant is temporarily unavailable. Please try again later.";
const clampSeconds = (v: unknown, fallback: number) => {
  const n = typeof v === "number" ? v : Number.parseInt(String(v ?? ""), 10);
  return Number.isFinite(n) ? Math.min(Math.max(Math.round(n), 1), 86_400) : fallback;
};

export async function POST(req: NextRequest) {
  if (!API_KEY) return bad("Server is not configured.", 503);
  const secret = sessionSecret();
  if (!secret) return bad("Server is not configured.", 503);
  const raw = await req.text();
  if (raw.length > MAX_BODY) return bad("Request too large.", 413);
  let body: Json;
  try {
    body = JSON.parse(raw) as Json;
  } catch {
    return bad("Invalid JSON.");
  }
  if (typeof body !== "object" || body === null || Array.isArray(body)) return bad("Invalid request.", 422);

  const op = body.op;
  const cid = typeof body.conversation_id === "string" ? body.conversation_id : "";
  let method = "POST";
  let path = "";
  let payload: Json = {};
  let accountOp = false;

  if (op === "start") {
    path = "/discover/conversations";
    if (typeof body.message === "string" && body.message.trim()) payload = { message: body.message.slice(0, 1000) };
  } else if (op === "message" || op === "action" || op === "patch" || op === "resume") {
    if (!ID.test(cid)) return bad("Invalid conversation.", 400);
    if (op === "resume") {
      // Read-only: the API answers only the session that created the conversation (the signed cookie below), and does not
      // refresh the conversation's expiry. The browser keeps nothing but this opaque id.
      method = "GET";
      path = `/discover/conversations/${cid}`;
    } else if (op === "message") {
      if (typeof body.message !== "string" || !body.message.trim()) return bad("Message is required.", 422);
      path = `/discover/conversations/${cid}/messages`;
      payload = { message: body.message.slice(0, 1000) };
    } else if (op === "action") {
      const allowed = ["skip", "search", "alternatives", "reset", "compare", "set_budget", "dismiss_idea"];
      if (typeof body.action !== "string" || !allowed.includes(body.action)) return bad("Unknown action.", 422);
      path = `/discover/conversations/${cid}/actions`;
      payload = { action: body.action };
      if (Array.isArray(body.product_ids)) payload.product_ids = body.product_ids.filter((x) => typeof x === "string").slice(0, 4);
      if (typeof body.max === "number") payload.max = Math.round(body.max);
      if (body.action === "dismiss_idea") {
        if (typeof body.idea_id !== "string" || !IDEA_ID.test(body.idea_id)) return bad("Invalid idea.", 422);
        payload.idea_id = body.idea_id;
      }
    } else {
      method = "PATCH";
      path = `/discover/conversations/${cid}/requirement`;
      // Only editable fields are forwarded; backend-computed fields are never sent back.
      const editable = ["relationship", "occasion", "interests", "personality", "budget_min", "budget_max", "excluded_categories",
        "excluded_brands", "excluded_products", "gift_style", "only_retailers", "novelty", "price_preference", "delivery_location"];
      const fields = typeof body.fields === "object" && body.fields ? (body.fields as Json) : {};
      payload = Object.fromEntries(Object.entries(fields).filter(([k]) => editable.includes(k)));
    }
  } else if (typeof op === "string" && PROFILE_OPS.includes(op)) {
    // CSRF layer 1 (the API checks the per-session CSRF token as layer 2, exactly as for every account call).
    if (!sameOrigin(req.headers)) return NextResponse.json({ detail: "The request could not be verified. Reload the page and try again.", code: "csrf_failed" }, { status: 403 });
    const recipient = typeof body.recipient_id === "string" ? body.recipient_id : "";
    if (op === "profile_preview") {
      if (!RECIPIENT_ID.test(recipient)) return bad("Invalid recipient.", 422);
      path = "/discover/profile/preview";
      payload = { recipient_id: recipient };
    } else {
      if (!ID.test(cid)) return bad("Invalid conversation.", 400);
      path = `/discover/conversations/${cid}/profile`;
      if (op === "profile_apply") {
        if (!RECIPIENT_ID.test(recipient)) return bad("Invalid recipient.", 422);
        payload = { recipient_id: recipient };
      } else {
        method = "DELETE";
      }
    }
  } else if (typeof op === "string" && MEMORY_OPS.includes(op)) {
    if (!sameOrigin(req.headers)) return NextResponse.json({ detail: "The request could not be verified. Reload the page and try again.", code: "csrf_failed" }, { status: 403 });
    if (!ID.test(cid)) return bad("Invalid conversation.", 400);
    if (op === "memory_candidates") {
      method = "GET";
      path = `/discover/conversations/${cid}/memory`;
    } else if (op === "memory_save") {
      const kind = typeof body.kind === "string" ? body.kind : "";
      const text = typeof body.text === "string" ? body.text.trim().slice(0, 200) : "";
      if (!MEMORY_KINDS.includes(kind) || !text) return bad("Please check what you entered.", 422);
      path = `/discover/conversations/${cid}/memory`;
      payload = { kind, text };
      if (typeof body.candidate_id === "string" && CANDIDATE_ID.test(body.candidate_id)) payload.candidate_id = body.candidate_id;
    } else {
      path = `/discover/conversations/${cid}/memory/dismiss`;
      if (body.dismiss_all === true) payload = { dismiss_all: true };
      else if (typeof body.candidate_id === "string" && CANDIDATE_ID.test(body.candidate_id)) payload = { candidate_id: body.candidate_id };
      else return bad("Please check what you entered.", 422);
    }
  } else if (typeof op === "string" && Object.hasOwn(TOOL_OPS, op)) {
    if (!sameOrigin(req.headers)) return NextResponse.json({ detail: "The request could not be verified. Reload the page and try again.", code: "csrf_failed" }, { status: 403 });
    const t = TOOL_OPS[op];
    if (t.needsCid && !ID.test(cid)) return bad("Invalid conversation.", 400);
    path = t.path(cid);
    payload = toolPayload(body);
    if (t.accountOnly) accountOp = true;
    if (typeof payload.recipient_id === "string" && !RECIPIENT_ID.test(payload.recipient_id)) return bad("Invalid recipient.", 422);
    if (payload.recipient_id) accountOp = true;
    if (op === "bundle_from_chat") accountOp = false; // works for anonymous chats too; a chat with a saved profile is checked by the API
  } else {
    return bad("Unknown operation.", 422);
  }

  // The login cookie is HttpOnly: only this server reads it. It is forwarded in a header a browser cannot set, on EVERY discovery call,
  // so that a conversation built from a saved profile stays reachable by its own account and by nobody else.
  const secure = cookieSecure(req.headers.get("host"));
  const authName = authCookieName(secure);
  const login = req.cookies.get(authName)?.value;
  // Profile and memory operations are all account operations: a login is required, the CSRF token is forwarded, errors are mapped.
  const isToolOp = typeof op === "string" && Object.hasOwn(TOOL_OPS, op);
  const isProfileOp = (typeof op === "string" && (PROFILE_OPS.includes(op) || MEMORY_OPS.includes(op))) || isToolOp;
  if (((isProfileOp && !isToolOp) || accountOp) && !login) {
    return NextResponse.json({ detail: "Please sign in to continue.", code: "unauthenticated" }, { status: 401, headers: { "cache-control": "no-store" } });
  }

  // Anonymous session: validate the signed cookie; a missing, forged or tampered one is replaced by a new random session.
  // Only headers built here are sent to the API, so a browser can never supply its own rate-limit identity.
  const cookie = cookieName(secure);
  const presented = req.cookies.get(cookie)?.value;
  let token = presented ?? "";
  let fresh = false;
  if (!verify(secret, presented)) {
    token = mint(secret).token;
    fresh = true;
  }
  const clientIp = trustedClientIp(req.headers.get("x-forwarded-for"));
  const forward: Record<string, string> = { "content-type": "application/json", "x-api-key": API_KEY, [SESSION_HEADER]: token };
  if (fresh) forward[NEW_SESSION_HEADER] = "1";
  if (clientIp) forward[CLIENT_IP_HEADER] = clientIp;
  if (login) forward[AUTH_HEADER] = login.slice(0, 200);
  const csrf = req.headers.get(CSRF_HEADER);
  if (isProfileOp && csrf) forward[CSRF_HEADER] = csrf.slice(0, 128);

  try {
    const res = await fetch(`${API_URL}${path}`, {
      method,
      headers: forward,
      body: method === "GET" ? undefined : JSON.stringify(payload),
      signal: AbortSignal.timeout(45_000),
      cache: "no-store",
    });
    if (res.ok) {
      const out = NextResponse.json(await res.json());
      // Set (or refresh, sliding expiry) the cookie only after a successful call: a request that was refused does not
      // persist a freshly minted session, so retrying cannot dodge the new-session limit.
      out.cookies.set(cookie, token, cookieOptions(secure));
      return out;
    }
    if (isProfileOp && [400, 401, 403, 404, 409, 422].includes(res.status)) {
      // Only a short detail and code go back (never an upstream message or a stack trace), as for every account call.
      let upstream: unknown = null;
      try {
        upstream = await res.json();
      } catch {}
      const e = publicError(res.status, upstream);
      const out = NextResponse.json(e.json, { status: e.status, headers: { "cache-control": "no-store" } });
      if (res.status === 401 && e.json.code === "unauthenticated") out.cookies.set(authName, "", clearedAuthCookie(secure)); // that login is no longer valid
      return out;
    }
    if (res.status === 429 || res.status === 503) {
      let b: { code?: string; retry_after?: number; reset_at?: string } = {};
      try {
        b = await res.json();
      } catch {}
      const retry = clampSeconds(b.retry_after, clampSeconds(res.headers.get("retry-after"), 30));
      if (res.status === 429) {
        const code = b.code === "daily_limit" ? "daily_limit" : "rate_limited";
        const out: Record<string, unknown> = { detail: code === "daily_limit" ? DAILY_LIMIT : RATE_LIMITED, code, retry_after: retry };
        if (code === "daily_limit") out.reset_at = plausibleResetAt(b.reset_at, retry);
        return NextResponse.json(out, { status: 429, headers: { "retry-after": String(retry) } });
      }
      if (b.code === "service_unavailable") {
        return NextResponse.json({ detail: UNAVAILABLE, code: "service_unavailable", retry_after: retry }, { status: 503, headers: { "retry-after": String(retry) } });
      }
    }
    const known: Record<number, string> = {
      404: "This conversation has expired. Start a new one.",
      422: "Please check what you entered.",
    };
    const status = known[res.status] ? res.status : 502;
    const headers: Record<string, string> = {};
    const retry = res.headers.get("retry-after");
    if (retry) headers["retry-after"] = retry;
    return NextResponse.json({ detail: known[res.status] ?? "The discovery service is unavailable." }, { status, headers });
  } catch {
    return bad("The discovery service is unavailable.", 502);
  }
}
