# GiftBro 2.0 — Migration Plan (Streamlit → Next.js with Stitch design)

Status: PLAN awaiting approval. No phase below has started.
Principles: strangler migration; the Python engine, Gemini integration, API and data are never replaced, only extended; Streamlit keeps working until parity; every phase ends at a gate (deliverables, acceptance tests, security checks, your sign-off). No commits, pushes or history changes are part of any phase unless you ask for them.

## 0. Baseline (verified now)
- Python backend: engine, coach, Gemini service, SQLite (51 history rows, 2 favorites), FastAPI `POST /recommend` with API key, rate limiting and validation; 32 tests passing; `pip-audit` clean.
- Streamlit UI running; Next.js scaffold in `frontend/` (interim purple theme, motion layer, real-API discover flow, preview pages); `npm audit` shows 0 production vulnerabilities; browser test run passed 29 of 32 checks with the 3 failures traced to test-script defects.
- Stitch export audited (`docs/STITCH_DESIGN_AUDIT.md`).

## 1. Decisions required before Phase A
See the Frontend Architecture doc section 13: missing seventh design, icon set, imagery policy, Motion-Primitives docs, claims policy, missing screens, commerce exclusion, duplicate folder.

## 2. Phases

### Phase A — Design foundation (no feature work)
**Deliverables**
1. Port Stitch tokens into `frontend/app/globals.css` (`@theme`): colours, radii, spacing, shadows, glass surfaces, named type scale.
2. `next/font` for Playfair Display and Plus Jakarta Sans; remove Geist.
3. Icon decision implemented (subset, self-hosted).
4. Retune `lib/motion-tokens.ts` to the Stitch spec (150/300/750/2400 ms, curves, spring 180/24/1).
5. `ui/` primitives: Button, Chip, Input, Select, Checkbox, Badge, Card, Avatar, ProgressBar, Skeleton.
6. Shell: Header (with **mobile drawer**), Footer, CommandSearch; contrast and 12 px minimum enforced.
7. Remove unused interim styling.

**Acceptance**
- Visual review against the Stitch PNGs at 1280 and 390 px.
- axe: zero serious/critical violations on shell pages; keyboard-only navigation works including the drawer.
- Lighthouse accessibility ≥ 95 on the shell; no third-party runtime requests (fonts, CDN, images).
- Existing tests green.

### Phase B — Recommendation journey on the real API
**Deliverables**
1. Home (Stitch homepage) with truthful content and concierge prompt → discover hand-off.
2. Discover form restyled; results board with Stitch product card (match badge, rationale, tags, concept badge); filter, sort, compare tray (client-side).
3. **Gift reveal rework**: plum stage, 5-stage choreography, pedestal cards, data-gated, skippable, reduced-motion fallback.
4. Wishlist: keep local store; UI per Stitch.
5. BFF proxy hardened: forward client identity safely so per-user rate limits work; CSP added.

**Acceptance**
- E2E (desktop, mobile, reduced motion): search → reveal → results → save → details.
- Budget respected on every card (property test on the API response).
- Reveal never delays results beyond data arrival plus ≤ 2.4 s, always skippable; reduced motion collapses to a short fade.
- Performance budgets recorded (LCP, CLS, INP) and met.
- Backend tests unchanged and green; `/recommend` contract unchanged.

### Phase C — Backend foundations for the remaining screens
**Deliverables** (see the Database Design and API Design docs)
1. SQLAlchemy + Alembic; baseline migration mirrors the **existing** SQLite schema; **backup and dry-run on a copy first**.
2. Additive tables: users, sessions, recipients, traits, memories, conversations, messages, wishlists, bundles, occasions, reminders, consents.
3. Endpoints grouped per module with OpenAPI; generated TypeScript client.
4. Legacy data (51 history rows, 2 favorites) preserved; claim-legacy flow designed, **not run without your approval**.

**Acceptance**
- Migration applies and rolls back on a copy; row counts and checksums match.
- No destructive statement in any migration.
- Contract tests for every endpoint; error envelope contains no internals.

### Phase D — Authentication and accounts
**Deliverables**: register/login/logout, Argon2id (existing helper), httpOnly Secure SameSite sessions, CSRF protection, lockout and rate limits, RBAC (`user`, `admin`), ownership checks (404 for others), consent management, account export and deletion, profile page, BFF forwards the session instead of the shared API key.

**Acceptance**: IDOR tests on every object endpoint; brute-force and enumeration tests; session expiry and logout invalidation; admin routes rejected for non-admins; password policy; no secrets in logs; security re-scan.

### Phase E — Dashboard, recipients, wishlist, occasions
**Deliverables**: Dashboard (Stitch) driven by real data; recipient dossiers with consent-gated memory (edit, delete, clear, opt-in/out); server wishlist replacing the local store (with a one-time import of local items); occasions and reminders (consented, configurable timing).

**Acceptance**: every number on screen traceable to data; no mock people/metrics; memory off by default; deletion verified across tables; reminders respect consent and timezone.

### Phase F — Conversational assistant
**Deliverables**: conversation API with SSE streaming; tool-grounded assistant using the real recommender (search, refine, compare, bundle, profile); structured recommendation cards; refine chips; error handling and deterministic fallback; Gemini spend and rate caps; Assistant UI (three-column Stitch layout) with typing indicator and streaming that never blocks input.

**Acceptance**: closed-world test (assistant never returns a product not in the catalogue); budget hard-filter property tests; prompt-injection suite; Gemini outage simulation degrades gracefully; streaming cancellation works; chat log accessible.

### Phase G — Studio and bundler
**Deliverables**: bundler with exact integer-paise totals and `total ≤ budget` enforced server-side; Studio tabs (bundler, card, wrap/seal, unboxing preview) from Stitch; message generator via Gemini with tone and length; presentation ideas.
**Excluded**: ordering, courier, payments, delivery tracking.

**Acceptance**: bundle total never exceeds budget (property tests); generated text is clearly AI-assisted and editable; no commerce actions present.

### Phase H — Motion and interaction polish
**Deliverables**: Motion-Primitives adopted where verified; tilt with glare, magnetic buttons, shared-element transitions, scroll reveals, animated counters, tab and modal transitions across all screens; shimmer defined; global reduced-motion handling and a user toggle.

**Acceptance**: transform/opacity only; no layout shift; keyboard and touch parity; frame-rate and bundle budgets met on a mid-range mobile profile; reduced-motion run of every flow passes.

### Phase I — Hardening, performance, deployment prep
**Deliverables**: full security re-audit (OWASP Top 10, dependency, secrets, headers, CSP, rate limits, upload/LLM abuse), load tests, containers, staging, observability, backup automation, runbooks, rollback rehearsal.

**Acceptance**: no critical/high findings; restore drill passed; cost per active user measured.

### Phase J — Cutover
**Criteria** (all required): parity checklist with Streamlit complete; two weeks of stable staging; data verified; you approve. Then Streamlit is retired (code retained in history; no deletion without approval).

## 3. Data and backend integration rules
- `recommender.py`, `ai_coach.py`, `gemini_service.py` are not rewritten. New behaviour (semantic retrieval, rerank, explanations) is added behind the same interfaces and compared against the current engine as a regression oracle.
- SQLite remains the development database; production target is PostgreSQL with pgvector (pending your hosting decision). Every schema change is additive and backed up first.
- The catalogue stays labelled "concept" until a provider supplies verified data.

## 4. Risk register

| Risk | Mitigation |
|---|---|
| Design assets are mock (remote AI images, invented people, metrics, claims) | Content policy; placeholders; remove claims until true |
| Missing screens (results, auth, wishlist, occasions, recipient detail) | Design first or compose from components; decision required |
| Motion-Primitives docs unverified | Build on `motion/react`; verify before adopting |
| Reveal feels slow | Data-gated, skippable, 2.4 s cap, replay optional |
| Accessibility regressions from the design (small text, low-contrast accents, no mobile nav) | Contrast policy, 12 px minimum, drawer nav, axe gates |
| Shared rate limit behind proxy | Forward client identity; per-session limit in BFF |
| Dual-UI drift | Single API; parity checklist; fixed cutover criteria |
| Gemini cost/latency/503s (observed) | Timeouts, fallbacks, caps, caching |
| Data loss in migration | Backup, dry-run, additive migrations, row-count checks |
| Scope | Phases are independent gates; P3 features are cut first |

## 5. What will not be done without your approval
Deleting or moving any file (including the duplicate Stitch folder), modifying the database, running migrations, installing new dependencies (Vitest, Playwright, icon packages), changing Git state, rendering any invented metric or privacy claim, or retiring Streamlit.


## 6. Backend integration plan

Goal: the Next.js frontend uses the **same engine** as Streamlit through the API, with no change to ranking behaviour.

| Capability | Today | Plan |
|---|---|---|
| Recommend | Streamlit calls `recommend_gifts` directly; API `POST /recommend` exists | Next.js uses `POST /recommend` via the BFF proxy (already working). Add optional parameters the Streamlit form already supports (gift style, personalization level, avoid items, mode, exclusions) without changing defaults. |
| Coach text | `generate_gift_advice` called in both | unchanged; returned in the same response |
| Gemini | only in Streamlit (`ask_gemini`) | new `POST /recommendations/{run}/gemini` wrapping `generate_gemini_advice`, keeping the same timeout, fallback chain and per-session/global limits; response includes `status` |
| Favorites | `favorite_gifts` via `database.py` (Streamlit only) | wishlist endpoints on top of the same table (extended, not replaced) |
| History | `recommendation_history` (Streamlit only) | history endpoint on the same table |
| Search links | `shop_url()` builds Amazon/Google search URLs | exposed as `retailer_link.kind = "search"`; real product links only from verified providers |
| Auth | optional password gate (Streamlit), API key (API) | accounts and sessions in Phase D; BFF forwards the session |
| Rate limiting | in-memory per process | same module (`security.py`); Redis when scaled; client identity forwarded from the BFF |

Principles: no change to `recommender.py` scoring in the migration phases; every new endpoint reuses existing functions; contract tests compare API output to the direct function output for a fixed set of profiles (the existing engine is the oracle); the Streamlit app keeps working against the same modules throughout.

## 7. Database migration strategy

Detailed schema: `docs/GIFTBRO_2_0_DATABASE_DESIGN.md`. Summary of the safe procedure for the existing `giftbro.db` (51 history rows, 2 favorites at the time of writing):

1. **Backup first**: copy `giftbro.db` to a timestamped read-only file outside the served tree; record `PRAGMA integrity_check` and row counts.
2. **Dry run on the copy** with Alembic; compare counts and checksums.
3. **Baseline migration** describes the existing two tables exactly; no change to them.
4. **Additive migrations** create new tables (users, recipients, conversations, wishlists, bundles, occasions, consents, products with link provenance). No `DROP`, no column removal, no rewrites of legacy tables.
5. **Backfill** by idempotent scripts: catalogue to `products` (`kind = concept`), favorites to a default wishlist, history to `recommendation_runs`. Legacy rows stay unowned and invisible until the owner explicitly runs the **claim-legacy** step in an account.
6. **Dual-run**: Streamlit keeps reading the legacy tables; the new API reads the new ones; a consistency job compares both.
7. **Cutover and rollback**: legacy tables are kept untouched for a retention window; rollback is restoring the backup or continuing to use the legacy tables.
8. **PostgreSQL move** (if approved): schema via Alembic, verified data copy, single `DATABASE_URL` switch.
Nothing in this section is executed without your approval.

## 8. Scope decisions recorded (owner)
Excluded: checkout, orders, courier, delivery tracking, shipping, payment processing. Retained: discovery, recommendations, comparisons, wishlists, bundles, verified retailer links. Claims policy: only implemented, verified statements. See `docs/GIFTBRO_2_0_DECISIONS.md`.
