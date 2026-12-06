# Rate limiting, AI budget, anonymous session cookie and the recommendation dialog

Status: implemented for **local development and a single backend instance**. The limits are **beta defaults, not permanent
production values**. Read "Limitations" before deploying anywhere.

## 1. What is limited

| Limit | Default | Counted per | Response when exceeded |
|---|---|---|---|
| General API requests | 60 / minute | anonymous session | HTTP 429 |
| IP protection | 120 / minute | IP address | HTTP 429 |
| New conversations | 10 / 10 minutes | anonymous session | HTTP 429 |
| New anonymous sessions | 30 / minute | IP address | HTTP 429 |
| AI attempts | 10 / minute | anonymous session | HTTP 429 |
| AI attempts per day (UTC) | 30 | anonymous session | HTTP 429, code `daily_limit` |
| Global AI attempts per day (UTC) | 500 | the whole API process | **HTTP 503** |

All of them are environment variables (section 3). Nothing else in the code holds a limit.

Which routes: every `/discover/*` route counts against the IP and session limits (`POST /discover/conversations` also counts as a
new conversation). `GET /health` and the frontend's availability check are not limited. The legacy `/recommend` route keeps its
own limits (`GIFTBRO_RECOMMEND_LIMIT`, `GIFTBRO_AUTH_FAIL_LIMIT`) and is unchanged.

A request that is refused consumes nothing at any tier, and refused requests never extend a window.

## 2. Architecture

```
Browser ── cookie gb_sid = <random id>.<HMAC signature> (HttpOnly, SameSite=Lax, Secure in production)
   │
Next.js  /api/discover
   │  1. validate the cookie signature; missing or forged -> mint a new random session
   │  2. only headers built here go to the API (a browser can never supply its own identity)
   │  3. forward X-API-Key, X-GiftBro-Session, and X-GiftBro-New-Session only when it just minted one
   │     (client IP is forwarded only when GIFTBRO_TRUSTED_PROXY_HOPS > 0; default 0 = nothing)
   ▼
Python API  /discover/*
   │  identity = (verified session id, IP)    IP = direct peer address; forwarded headers only from trusted proxies
   ▼
RateLimitService: one atomic check across the IP, session, new-conversation and new-session quotas
   ▼
AI call sites (discovery/llm.py, gemini_service.py): AIBudget.try_consume() immediately before EVERY outbound attempt
   ▼
RateLimitStore (interface) ── MemoryStore (today)  ┄┄  a shared store such as Redis (NOT implemented)
```

Code: `ratelimit/` (`config.py`, `store.py`, `identity.py`, `policy.py`, `ai_budget.py`, `errors.py`, `runtime.py`);
`discovery/api_routes.py` (enforcement); `frontend/lib/session.ts` and `frontend/app/api/discover/route.ts` (session and error
contract); `frontend/app/discover/ChatDiscover.tsx` and `components/discover/RateLimitNotice.tsx` (the 429 experience).

### Per-user limits later
There are no user accounts yet. When authentication exists, replace the session key with a verified user id (same quotas, separate
independent values); the global AI cap stays as a separate emergency safeguard.

## 3. Environment variables

Python API (`.env`):

| Variable | Default | Meaning |
|---|---|---|
| `GIFTBRO_RATELIMIT_ENABLED` | `1` | master switch |
| `GIFTBRO_RATELIMIT_MODE` | `enforce` | `log_only` logs what WOULD be blocked and blocks nothing (the AI budget is never relaxed) |
| `GIFTBRO_RATELIMIT_BACKEND` | `memory` | only `memory` exists; any other value stops start-up |
| `GIFTBRO_LIMIT_SESSION_PER_MIN` | `60` | general requests per session per minute |
| `GIFTBRO_LIMIT_IP_PER_MIN` | `120` | requests per IP per minute. **Not applied to shared addresses (loopback) until hosting is chosen**, see section 4 |
| `GIFTBRO_ENFORCE_SHARED_IP_LIMITS` | `0` | `1` forces the per-address limits on even for shared (loopback) addresses: for a deployment whose address handling is verified, and for tests of the mechanism |
| `GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS` | `10` | new conversations per session per window |
| `GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS_WINDOW_SECONDS` | `600` | that window |
| `GIFTBRO_LIMIT_NEW_SESSIONS_PER_MIN` | `30` | brand-new sessions per IP per minute. **Not applied to shared addresses** (section 4) |
| `GIFTBRO_LIMIT_GLOBAL_NEW_SESSIONS_PER_MIN` | `600` | emergency ceiling for the whole service: brand-new sessions per minute (HTTP 503 when reached) |
| `GIFTBRO_LIMIT_GLOBAL_NEW_CONVERSATIONS_PER_MIN` | `600` | emergency ceiling for the whole service: new conversations per minute (HTTP 503) |
| `GIFTBRO_LIMIT_SESSION_AI_PER_MIN` | `10` | AI attempts per session per minute |
| `GIFTBRO_LIMIT_SESSION_AI_PER_DAY` | `30` | AI attempts per session per UTC day |
| `GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY` | `500` | global AI attempts per UTC day |
| `GIFTBRO_TRUSTED_PROXIES` | empty | comma-separated addresses/networks of proxies you operate |
| `GIFTBRO_CLIENT_IP_HEADER` | empty | the header to read the client IP from, honoured only when the direct peer is in the list above |
| `GIFTBRO_SESSION_SECRET` | none | shared signing secret, at least 32 random characters. **Required in production**; the API refuses to start without it |

Frontend (`frontend/.env.local`): `GIFTBRO_SESSION_SECRET` (the same value), `GIFTBRO_ENV=production` in production,
`GIFTBRO_SESSION_COOKIE_NAME` (default `gb_sid`, `__Host-gb_sid` when Secure), `GIFTBRO_SESSION_TTL_DAYS` (7),
`GIFTBRO_COOKIE_SECURE` (`auto`), `GIFTBRO_TRUSTED_PROXY_HOPS` (0).

Values must be whole numbers of at least 1. Invalid values stop the API from starting (it never runs with a silent bypass).
Limit and budget values are never sent to browsers.

## 4. Client IP and forwarded headers

No hosting provider is configured. By default the API uses the **direct peer address** and ignores `X-Forwarded-For` and every
other forwarded header. A forwarded header is read only when the direct peer is inside `GIFTBRO_TRUSTED_PROXIES` and
`GIFTBRO_CLIENT_IP_HEADER` names the header; the list is then read from the right, skipping proxies you operate, and any malformed
entry falls back to the direct peer. Next.js only fills `x-forwarded-for` when it is missing, so a client-supplied value survives
and cannot be trusted; the frontend therefore forwards a client address only when `GIFTBRO_TRUSTED_PROXY_HOPS` is set.

**Per-address limits are DEFERRED until hosting is selected (project decision, 2026-11-22).** Behind our own Next.js server every
visitor reaches the API from the same address (loopback in local development), so a per-address counter would be one counter for
everyone: in testing, 40 failed sign-ins by one visitor locked a different user out for 15 minutes. The API therefore classifies an
address as **shared** (`ratelimit.identity.is_shared_address`: loopback, unspecified or missing) and, for shared addresses:

| Still applied | Not applied (deferred) |
|---|---|
| per-session request and new-conversation limits, **global and per-session AI budget**, per-account sign-in lockout, the service-wide emergency ceilings | the per-address request limit and **new-session limit**; the per-address and per-(account, address) sign-in lockout scopes; the per-address sign-up cap |

A forwarded header is never trusted blindly: a real client address is used only when the direct peer is a configured trusted proxy.
When one is, its client address is **not** shared and every per-address limit applies to it normally. Setting
`GIFTBRO_ENFORCE_SHARED_IP_LIMITS=1` forces the limits on regardless. The architecture is in place and tested for real addresses
(`tests/test_shared_address.py`), and the end-to-end `ip` and `accounts` stacks run with enforcement forced on.

**Status: per-address protection is NOT fully operational.** In local development it is intentionally off, and in production it stays
pending hosting selection plus trusted-proxy configuration (`GIFTBRO_TRUSTED_PROXIES`, `GIFTBRO_CLIENT_IP_HEADER`, and
`GIFTBRO_TRUSTED_PROXY_HOPS` in the frontend). Until then a single address can send many requests; the per-session limits, the
service-wide emergency ceilings and the global AI budget are the protection that applies. Do not describe per-address protection as active.

**Why the per-address new-session limit is deferred too (changed 2026-12-06).** On a shared address it was one counter of 30 a minute for
every visitor: of 150 people arriving together, 28 got in. It is now applied only to real client addresses.

**What this costs.** Without a client address nothing can tell a flood from a crowd. Someone who discards their cookie gets a new session
and a new allowance; only the ceilings bound them, and whoever fills a ceiling makes new visitors wait (up to a minute at a time).
Visitors already holding a session are not affected by the new-session ceiling. Configure trusted proxies before a public launch.

## 5. The anonymous session cookie

* Purpose: an anonymous rate-limiting identifier. It is **not** verified user identity, and it is not used for advertising or tracking.
* Value: a random 128-bit id from the operating system's CSPRNG plus an HMAC-SHA256 signature. It contains no personal information.
* Attributes: `HttpOnly`, `SameSite=Lax`, `Path=/`, `Secure` in production (the `__Host-` prefix is used when Secure), no `Domain`.
  `Secure` is not set on a loopback address (http://127.0.0.1) so local development works.
* Expiry: 7 days, sliding (refreshed on each successful call).
* Validation: Next.js and the API both verify the signature; an unsigned, forged or edited value is ignored and replaced.
* Clearing cookies mints new sessions, which is why the IP limit and the new-session limit exist. A refused request never persists
  a freshly minted session, so retrying cannot dodge the new-session limit; reusing a valid session never counts against it.
* Treat it as a strictly necessary cookie for service protection; confirm with whoever handles your privacy obligations.

## 6. AI budget

* What is counted: every **outbound provider attempt**, reserved immediately before the call. Retries, fallback models, timeouts, errors
  and empty answers all count and nothing is refunded. A model skipped by the cool-down makes no attempt and is not counted.
* One atomic all-or-nothing check covers the global per-day, session per-day and session per-minute counters.
* Before a turn that may use the AI, the API checks (without counting) and refuses up front: HTTP 503 `service_unavailable` when the
  global budget is exhausted ("GiftBro's assistant is temporarily unavailable. Please try again later."), HTTP 429 `daily_limit` for a
  session's daily allowance, HTTP 429 `rate_limited` for its per-minute allowance. Nothing in the conversation changes.
* If the budget runs out in the middle of a turn, that turn finishes on the existing non-AI path and the reply carries a notice.
* The budget is never silently bypassed. `log_only` mode does not relax it.

### What this is not
* It counts **attempts**, not tokens or money. A long prompt costs the same attempt as a short one.
* **Recommended future work:** a token budget read from the provider's usage metadata, a monetary estimate with a daily spend cap,
  provider-side billing budgets and quota alerts, and alerts at 70% and 90% of each daily budget. Those, not request counts, are the
  real spending controls. `GIFTBRO_LLM=0` remains the emergency kill switch.

## 6b. HTTP contract

```
429 {"detail": "You're making requests a little too quickly. Please wait before trying again.", "code": "rate_limited", "retry_after": 42}
429 {"detail": "You've reached your daily GiftBro AI limit. Your allowance will reset at the displayed time.", "code": "daily_limit", "retry_after": 40000, "reset_at": "2026-11-21T00:00:00Z"}
503 {"detail": "GiftBro's assistant is temporarily unavailable. Please try again later.", "code": "service_unavailable", "retry_after": 40000}
```
`Retry-After` is sent as a header too. No limit or budget number is ever included. `reset_at` (daily limit only) is the exact UTC
instant the daily counters reset (00:00 UTC). The Next.js proxy accepts it only if it is in the future and within 48 hours, otherwise it
derives it from `Retry-After`; the browser then shows it **in the visitor's own time zone**, and if no credible time is available it
promises none ("... Please try again later."). A global-budget 503 never shows a reset time.

## 7. Limitations (important)

* **The in-memory store is not shared.** Several instances or workers (`uvicorn --workers N`) each keep their own counters, so every
  limit is multiplied by the number of instances. It is **not safe for multi-instance production**.
* **Counters reset when the process restarts**, including the daily AI budget. The in-memory global budget is therefore **not a
  durable spending safeguard**.
* Other processes (for example the Streamlit app, which has its own `GIFTBRO_GEMINI_*` limits) have separate counters and are not
  counted against the API's budget.
* Conversation state is also in memory per process; multi-instance deployment needs a shared conversation store (or sticky routing)
  as well as shared counters.
* Memory is bounded (oldest keys are dropped under a flood of unique keys), which also resets those counters.
* **Per-address (per-IP) protection is deferred** and not operational for shared/loopback addresses until hosting and trusted-proxy configuration are chosen (section 4).

## 8. Moving to Redis (or another shared store) later

Not installed, not configured, not claimed. Requirements when production needs more than one instance:

1. Implement `ratelimit.store.RateLimitStore`: `try_consume(quotas)` **atomic across all quotas, all-or-nothing** (for example a Lua
   script), `peek`, `reset`; counters must expire by themselves. It must pass `StoreContract` in `tests/test_ratelimit.py`.
2. Add the backend name to `LimitConfig` (currently only `memory` is accepted) and pass a connection URL by environment variable.
3. Use TLS and authentication; persistence is not needed. Define the failure mode: fall back to a stricter local limiter and alert;
   never fail open.
4. Move the conversation store to the shared store too, and have the Streamlit process use the same store for AI budget counting.
5. Configure the trusted proxy settings for the chosen host (section 4).
6. Monitor: 429 rate above 2% over 5 minutes, global limit usage above 70%, daily AI budget above 80%, store errors.

## 9. Migration and rollback

1. Deploy with `GIFTBRO_RATELIMIT_MODE=log_only` and watch the `giftbro.ratelimit` log ("WOULD BLOCK" lines; identifiers are keyed
   hashes, never raw IPs or session ids).
2. Tune the limits from real traffic.
3. Switch to `enforce`. Roll back instantly with `GIFTBRO_RATELIMIT_MODE=log_only` (or `GIFTBRO_RATELIMIT_ENABLED=0` as a last resort).
4. `GIFTBRO_DISCOVER_LIMIT` is retired; the API ignores it.

## 10. HTTP 429 experience (Discover page)

* The page reads `Retry-After` (seconds or an HTTP date), shows the approved message and a live countdown, then a "Try again" button.
* The conversation, the search brief and the user's unsent text are preserved; duplicate submissions are impossible while waiting;
  nothing is ever retried automatically. A second 429 starts a new countdown.
* Screen readers: the message is an alert once; a polite live region updates roughly every 10 seconds and when the wait ends.
* HTTP 503 (global budget) shows its message with no countdown and no reset time; the user decides when to try again.
* The individual daily allowance shows "You've reached your daily GiftBro AI limit. Your allowance will reset at the displayed time." and
  "Resets at <local time>" (weekday and date when it is not later today). No countdown. The conversation, brief and unsent text are kept.

## 11. Recommendation dialog (Gift Reveal)

`role="dialog"`, `aria-modal`, named "Your gift recommendations", described by an Escape hint. While open, everything behind it is
`inert` (not focusable, not clickable, not in the accessibility tree) and Tab/Shift+Tab are trapped; a `focusin` guard returns focus
if it ever escapes. **Escape closes the dialog at any time** (during playback or completed): it stops the animation, never skips,
restarts or navigates, and no recommendation is removed. Focus returns to the element that opened it (the Recommendations heading
if nothing was focused, as on the demo page). Announcements: one polite message when it opens and one when it is ready.

## 12. Local development

```bash
# 1. API (project root). The dev session secret is used automatically when GIFTBRO_ENV is not "production" (a warning is logged);
#    to use your own, put GIFTBRO_SESSION_SECRET=<32+ random characters> in .env.
venv\Scripts\python.exe -m uvicorn api:app --host 127.0.0.1 --port 8000
# 2. Frontend. frontend/.env.local needs GIFTBRO_API_KEY (and optionally the same GIFTBRO_SESSION_SECRET).
cd frontend && npm install && npm run build && npm run start
```
To watch the limits without blocking anyone, start the API with `GIFTBRO_RATELIMIT_MODE=log_only`. To try 429 behaviour quickly, start it
with small values, for example `GIFTBRO_LIMIT_SESSION_PER_MIN=5`. Restart the API after changing any variable: counters live in its memory.

## 12a. Deterministic time in tests (added 2026-11-28)

No rate-limit test waits for a limit window or a countdown to pass in real time.

| What | How time is controlled |
|---|---|
| Limiter, policy, AI budget (Python) | `MemoryStore(clock=...)` and `AIBudget(utcnow=...)` take injected clocks |
| Expiry and Retry-After through the real API (browser tests, "session" stack) | the stack runs `tests/support/e2e_clock_api.py`, which wraps the real app and lets a test move the store's clock **forward** |
| Countdown, announcements, daily reset time, a long pause like standby (browser tests) | Playwright's controllable page clock (`page.clock`), which exists only in the test browser |

**The test clock cannot be reached in production.** `api:app` never imports the harness (a test scans for that) and has no such route. The harness refuses to start unless `GIFTBRO_ENV=development`, `GIFTBRO_E2E_CLOCK=1` and a token of at least 16 characters are all set; its route answers only loopback callers with that token, cannot move time backwards, and the website does not forward to it. Never deploy `tests/` or start `tests.support.e2e_clock_api` on a server. **No limit value changed**; the test stack uses its own small limits, as before.

**Standby.** A computer that sleeps stops the whole test run, whatever the clock design, and tests running at that moment time out. `scripts/run-e2e-awake.ps1` asks Windows to stay awake for the duration of a run; it cannot override sleep that a person triggers.

## 13. Tests

* `python -m unittest discover -s tests` (rate-limit tests in `tests/test_ratelimit.py`).
* `cd frontend && npm install && npx playwright install chromium && npm run build && npm run test:e2e`. The end-to-end suite starts
  four isolated stacks itself (API 8101-8104, Next.js 3101-3104) with AI off and mock data; set `E2E_PYTHON` to use another Python.
* **Windows + OneDrive:** if the project folder is synced by OneDrive (for example under `Desktop`), Playwright can report
  `Error: No tests found` (0 tests in 0 files) even though the specs exist, because Node sees OneDrive-managed files as symbolic
  links and Playwright skips them. Keep the project in a folder OneDrive does not sync (for example `C:\dev\giftbro`), or run the
  tests from a copy outside OneDrive. Python tests and `npm run build` are not affected. Outside OneDrive the full suite exits
  cleanly on its own and leaves no browser, Node or Python processes or listening ports behind. Newly created files are found
  until OneDrive tags them, so results inside a synced folder depend on sync state and are not reliable.
* **Daily-reset boundary (simulated clock):** `tests/test_ratelimit_clock.py` checks the reset at 23:59:59.999999Z, 00:00:00Z and
  just after it, requests straddling the boundary, session and global counters, no early and no repeated reset, and the 503/429
  `reset_at` over HTTP. The reset instant is **00:00 UTC** (05:30 IST) and is not configurable. These tests use a simulated clock.
  They are **not** an observation of a real wall-clock midnight, which remains untested.
* **Manual screen-reader test:** `docs/NVDA_MANUAL_TEST_CHECKLIST.md` (NVDA + Chrome). Automated accessibility checks are not a
  substitute for it. The consolidated status of every outstanding test is in `docs/STAGE_B_TEST_REGISTER.md`.
