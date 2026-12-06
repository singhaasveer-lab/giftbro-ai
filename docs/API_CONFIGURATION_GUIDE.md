# API and credential configuration guide

Written from an inspection of the code in `C:\Projects\ai-gift-recommender` (2026-11-22). No credential was read, requested, generated or used; no external call was made.
Pricing and sign-up conditions below come from this project's own documents or are marked **not verified**: check the official page before you commit to anything.

**Rules for every credential:** put it only in a git-ignored local file (never in chat, never in a tracked file), never prefix it with `NEXT_PUBLIC_`, and never share it between people.
Local files: `.env` (project root, read by Python) and `frontend/.env.local` (read by Next.js server code). Both are git-ignored (verified with `git check-ignore`).

## 1. Inventory

| Service | Environment variable(s) | Required? | Status | Purpose |
|---|---|---|---|---|
| Google Gemini | `GEMINI_API_KEY` (+ optional `GEMINI_MODEL`, `GEMINI_FALLBACK_MODELS`, `GEMINI_TIMEOUT_MS`, `GIFTBRO_LLM`) | Optional (app works without it, deterministic fallback) | Implemented; key exists only in the original OneDrive `.env`, **not yet in the new project**; connectivity **NOT TESTED** in this audit | Free-text requirement extraction, search-query planning, personalised advice text |
| GiftBro API keys (own service, not external) | `GIFTBRO_API_KEYS` (API) and `GIFTBRO_API_KEY` (frontend) | **Required** (API denies `/recommend` with 503 if empty; the frontend key must be one of the API's) | You generate them locally | Frontend server to API authentication |
| Session signing secret (own) | `GIFTBRO_SESSION_SECRET` in **both** files, equal | Required in production; optional locally | You generate it locally | Signs the anonymous session cookie, CSRF, hashed log identifiers |
| Frontend to API address | `GIFTBRO_API_URL` (default `http://127.0.0.1:8000`) | Optional locally, required when API is elsewhere | Implemented | Where Next.js reaches the Python API |
| Amazon India (Creators API) | `AMAZON_CREATORS_CLIENT_ID`, `AMAZON_CREATORS_CLIENT_SECRET`, `AMAZON_PARTNER_TAG`, optional `AMAZON_CREATORS_CREDENTIAL_VERSION` (default 3.2), `AMAZON_CREATORS_SEARCH_PATH`, `AMAZON_CREATORS_API_BASE` | Optional | Adapter written from documentation, **never run against the live service**; search path is inferred; disabled until all three required values are set | Live product listings and prices |
| Flipkart Affiliate API | `FLIPKART_AFFILIATE_ID`, `FLIPKART_AFFILIATE_TOKEN`, optional `FLIPKART_API_BASE` | Optional | Same: documentation-based, **never run live**; disabled until both set; its terms may conflict with a multi-retailer comparison (needs your review) | Live product listings and prices |
| Retailer search links (Amazon, Flipkart, Google Shopping) | none | n/a | Plain search links, no API, never presented as verified listings | Fallback when no provider is connected |
| SMTP e-mail | `GIFTBRO_SMTP_HOST`, `_PORT`, `_USERNAME`, `_PASSWORD`, `_FROM`, `_SECURITY`, `_TIMEOUT_SECONDS`, `GIFTBRO_PUBLIC_URL` | Optional (needed only for password reset) | Implemented, **NOT CONFIGURED**; see `docs/SMTP_SETUP.md` | Password-reset e-mail |
| Product-discovery development mock | `GIFTBRO_DEV_MOCK_PROVIDER=1` | Optional, development only (refused in production) | Implemented | Labelled demonstration data |
| Image analysis / generation | none | n/a | **Not implemented** (Phase 7; needs a multimodal model, likely Gemini, with the same key) | planned |
| Voice | none | n/a | **Not implemented**; plan is the browser's built-in Web Speech API (no key, no server) | planned |
| Database service | none (SQLite files: `GIFTBRO_ACCOUNTS_DB`, `GIFTBRO_LEGACY_DB`) | n/a | Local files, no external DB; PostgreSQL appears only in planning documents | storage |
| Authentication provider | none | n/a | Built in (Argon2id + own sessions); no third-party login | accounts |
| File storage / CDN | none | n/a | **Not implemented** | planned |
| Notifications (push, SMS, WhatsApp) | none | n/a | **Not implemented**; no reminder is delivered by any mechanism | planned |
| Payments | none | n/a | **Not implemented** (group gifting would track contributions only) | planned |
| Paid shopping-search APIs (SerpApi, DataForSEO) | none | n/a | **Deliberately not integrated** (terms and cost unclear) | rejected |
| Myntra, Nykaa | none | n/a | No public API found; **not integrated** | rejected |

## 2. Gemini (findings)

* **Variable name:** `GEMINI_API_KEY` is read in exactly two places, `gemini_service.py` and `discovery/llm.py`, both server-side Python. It is not in any frontend file, the client bundle (0 files) or any API response.
* **Models:** primary `gemini-3.7-flash`, fallbacks `gemini-flash-latest,gemini-3.5-flash` (defaults in code and `.env.example`, overridable). **NOT TESTED** whether these names are available to your key: an earlier live check observed `429 RESOURCE_EXHAUSTED` on primary models for your key; the code skips such a model for 5 minutes and tries the next.
* **Error handling:** every failure returns `None` and the deterministic path answers; no exception text or key reaches a response or log (searched: no log or print statement near secrets).
* **Budget:** every outbound attempt (including retries and fallback models) reserves from an in-memory daily budget first (`GIFTBRO_LIMIT_SESSION_AI_PER_DAY=30`, `GIFTBRO_LIMIT_GLOBAL_AI_PER_DAY=500`; per-conversation 20/hour). **Limitation:** counters reset when the process restarts, so this is not a durable spending cap; set a spending/quota limit in Google's console as the real safeguard.
* **Legacy Streamlit path** has its own limits (`GIFTBRO_GEMINI_SESSION_LIMIT=5`, `GIFTBRO_GEMINI_GLOBAL_LIMIT=60`).

## 3. Shopping integrations (findings)

Both adapters are real code with parsers and tests against **sample payloads**, but have **never talked to the live services**: no listing from them has ever been verified. Both are disabled (reported as `not_configured`) until credentials exist. Amazon additionally needs an Associates account with qualifying sales (per the documentation read earlier: at least 10 in 30 days), so it may not be obtainable for a new project. Nothing is fabricated: with no provider configured, users see search links and an honest "not connected" state.

## 4. Environment-file audit (findings)

* **Missing from `.env.example`:** none (every `GIFTBRO_*`, `GEMINI_*`, `AMAZON_*`, `FLIPKART_*` name used by non-test Python code is listed). Matches `frontend/.env.example` for the frontend.
* **Duplicates:** none. **Unused entries:** none.
* **Incorrect names:** none found.
* **Documentation mismatch: CORRECTED.** `GIFTBRO_LLM_DEADLINE_SECONDS` is now `14` everywhere, matching the code default in `discovery/llm.py`.
* **Exposure to frontend:** no `NEXT_PUBLIC_*` variable anywhere; the three modules that read the API key and session secret contain no `"use client"`; the production client bundle contains none of the variable names.
* **Git:** no `.env*` or `*.db` is tracked; all are ignored.

## 4a. Quality note on secrets

`GIFTBRO_API_KEYS` and `GIFTBRO_SESSION_SECRET` are not obtained from anyone: generate them locally (this does not print them if you redirect or paste straight into the file):
`python -c "import secrets; print(secrets.token_urlsafe(32))"` for an API key, `token_urlsafe(48)` for the session secret.

## 5. Configuration guide per service

### Google Gemini (`GEMINI_API_KEY`), optional but recommended
* Sign-up: Google AI Studio, https://aistudio.google.com/apikey (sign in with a Google account, "Create API key").
* Put it in: project-root `.env` only: `GEMINI_API_KEY=...`. Not in `frontend/.env.local`.
* Permissions: none to choose; restrict in Google's console where offered and set a quota/spend limit.
* Cost: Google publishes a free tier and paid usage-based tiers; **not verified here**, see https://ai.google.dev/pricing . Treat it as usage-based.
* You already have a key (in the original OneDrive `.env`); restoring it needs your permission-approval step first. No new key is needed unless you decide to rotate.

### Amazon India Creators API, optional
* Sign-up: Amazon Associates India (https://affiliate-program.amazon.in), then the Creators API documentation linked from the Associates console (https://affiliate-program.amazon.com/creatorsapi/docs).
* Put in `.env`: `AMAZON_CREATORS_CLIENT_ID`, `AMAZON_CREATORS_CLIENT_SECRET`, `AMAZON_PARTNER_TAG` (your store/tracking ID), `AMAZON_CREATORS_CREDENTIAL_VERSION` (as shown for your credential; default 3.2).
* Cost: no usage fee was stated in the pages read; access depends on affiliate sales; **not verified**. Review the Associates agreement before showing prices publicly. After enabling, the inferred search path must be checked against live behaviour.
* Essential? No. Without it GiftBro shows search links and honest "not connected" states.

### Flipkart Affiliate API, optional
* Sign-up: https://affiliate.flipkart.com (API token from the affiliate dashboard).
* Put in `.env`: `FLIPKART_AFFILIATE_ID`, `FLIPKART_AFFILIATE_TOKEN`.
* Cost: none stated in the pages read; **not verified**. **Read the API terms first**: they restrict use to Flipkart's platform and may conflict with multi-retailer comparison. Confirm with Flipkart before enabling.
* Essential? No.

### SMTP (password reset), optional
* Any SMTP provider you already have (your mail host, ISP, or a provider's free SMTP tier; **I do not recommend or sign up for one**). Full steps: `docs/SMTP_SETUP.md`.
* Put in `.env`: `GIFTBRO_SMTP_HOST`, `GIFTBRO_SMTP_PORT`, `GIFTBRO_SMTP_USERNAME`, `GIFTBRO_SMTP_PASSWORD` (an app password), `GIFTBRO_SMTP_FROM`, `GIFTBRO_SMTP_SECURITY`, `GIFTBRO_PUBLIC_URL`.
* Essential? No for local use; needed for account recovery in any shared deployment.

### GiftBro's own secrets (not external)
* `GIFTBRO_API_KEYS` (`.env`) and `GIFTBRO_API_KEY` (`frontend/.env.local`): the same value on both sides (the API accepts a comma-separated list; the frontend sends one).
* `GIFTBRO_SESSION_SECRET`: identical in both files; 32+ characters; mandatory with `GIFTBRO_ENV=production`.

### Not available yet
Image analysis, voice, file storage, notifications and payments have no credentials because they are not built. When built, image analysis would reuse `GEMINI_API_KEY`; voice would use the browser (no key). I will ask before adding any other service.

## 6. Checklist: what you need to obtain

| # | Item | Where from | Goes in | Needed to start? |
|---|---|---|---|---|
| 1 | Gemini key | already yours (original `.env`) or aistudio.google.com/apikey | `.env` | Optional; recommended |
| 2 | API key | generate locally | `.env` `GIFTBRO_API_KEYS` **and** `frontend/.env.local` `GIFTBRO_API_KEY` | **Yes** (already exists in the original files) |
| 3 | Session secret | generate locally | both files, equal | Production only |
| 4 | SMTP details | your mail provider | `.env` | No |
| 5 | Amazon Creators credentials | Amazon Associates India | `.env` | No |
| 6 | Flipkart affiliate ID and token | affiliate.flipkart.com | `.env` | No |

Everything else needs nothing from you.
