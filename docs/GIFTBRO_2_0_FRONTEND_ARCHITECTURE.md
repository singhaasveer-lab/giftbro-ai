# GiftBro 2.0 — Frontend Architecture

Status: PLAN. Nothing in this document is implemented beyond the `frontend/` scaffold that already exists (see section 9).
Inputs: `docs/STITCH_DESIGN_AUDIT.md`, the earlier 2.0 planning documents, and a read-only review of the Python backend.

## 1. Existing backend (verified)

| Component | What it is | Preserve? |
|---|---|---|
| `recommender.py` | TF-IDF cosine plus rule signals (interest, occasion, relationship, personality, style, personalization, budget), hard budget filter (returns empty when nothing fits), avoid-list, exclusion list, category diversity, explanations | **Yes, unchanged** |
| `ai_coach.py` | Deterministic advice text | **Yes** |
| `gemini_service.py` | Optional structured enrichment of the top 5 candidates; timeout and model fallback; 4096-token output budget | **Yes** (add streaming later) |
| `database.py` | SQLite: `recommendation_history` (51 rows), `favorite_gifts` (2 rows); parameterised SQL; input sanitising | **Yes**; extended by migration, never replaced |
| `api.py` | FastAPI `POST /recommend` with API-key auth, rate limits, validation, security headers, CORS off | **Yes**; becomes the base of the 2.0 API |
| `security.py` | escaping, rate limiter, Argon2id, API-key check | **Yes** |
| `app.py` (Streamlit) | Current UI, ~2,000 lines | **Kept running** until the new frontend has parity |
| Tests | 32 passing | Keep green |

How the Streamlit UI talks to the backend today: **directly** (imports Python modules); it does not call the API. The Next.js frontend must therefore use the API, and logic that currently lives only in `app.py` (Gemini calls, rate limits, favorites and history) must be exposed as endpoints.

## 2. Recommendation

**Keep the Python backend and engine. Replace the Streamlit UI with a Next.js (App Router) + React + TypeScript + Tailwind CSS 4 + Motion for React frontend, in a strangler migration.**

| Option | Verdict |
|---|---|
| Restyle Streamlit with injected CSS | Cannot deliver the Stitch layouts, page transitions, 3D card tilt, shared-layout motion or the reveal stage. Rejected. |
| **Next.js frontend + FastAPI backend (recommended)** | Matches the designs, the motion spec and Motion-Primitives; the engine stays untouched. |
| Full rewrite in Node | Discards a tested engine and Gemini integration. Rejected. |
| Vite SPA instead of Next | Valid, but the scaffold, group-gifting share links and routing already favour Next. Kept as a fallback. |

## 3. Target architecture

```
Browser
  └─ Next.js 16 (App Router)  frontend/
       ├─ app/ routes (server components by default, "use client" only where motion/state is needed)
       ├─ app/api/*  thin Route Handlers (BFF proxy): holds the API key / session cookie server-side
       └─ components/ (ui, motion, features)
            │ HTTPS, same-origin cookies, CSRF header, SSE for chat
            ▼
FastAPI  (existing api.py, extended as a modular monolith)
       ├─ recommender.py / ai_coach.py / gemini_service.py   (unchanged core)
       ├─ new modules: auth, recipients, conversations, wishlists, occasions, studio
       └─ SQLite (dev) → PostgreSQL (production), via SQLAlchemy + Alembic
```

**Security boundary:** the browser never receives the backend API key. Until real accounts exist, the Next.js route handler injects it server-side (already implemented for `/api/recommend`). With accounts (Phase 5) the BFF forwards the user's httpOnly session instead.

**Known limitation of the current proxy:** the backend rate-limits by client IP, and behind the proxy that IP is the proxy itself, so the 20 requests/minute limit is shared by all visitors. Fix: forward the client IP in a trusted header, or rate-limit per session in the BFF.

## 4. Technology decisions

| Topic | Decision | Notes |
|---|---|---|
| Framework | Next.js 16 App Router, React 19, TypeScript strict | already scaffolded (16.4.6) |
| Styling | Tailwind CSS **v4**, tokens in `@theme` | Stitch uses v3 CDN config; tokens are ported, the CDN is **not** used |
| Motion | `motion/react` (verified: `npm install motion`, import from `motion/react`, `"use client"` or `motion/react-client`) | installed |
| Motion-Primitives | Copy selected primitives (e.g. text effect, tilt, magnetic, spotlight, animated background, in-view, morphing/transition components) into `components/motion/` **after verifying the official install steps** | `motion-primitives.com` returned **HTTP 403** to the automated fetch, so its docs/registry commands are **unverified**. Fallback: the project's open-source repository, or you paste the docs. Until then the system is built directly on `motion/react`. |
| Icons | **Decision needed**: Material Symbols (matches Stitch exactly) or Lucide (already installed, SVG, tree-shakeable) | Recommendation: self-host a **subset** of Material Symbols as SVG/variable-font to match the design, drop Lucide |
| Fonts | `next/font/google`: Playfair Display + Plus Jakarta Sans (self-hosted by Next, no runtime Google request) | replaces Geist |
| Utilities | `clsx`, `tailwind-merge` (installed) | |
| Data fetching | Server components + typed `fetch` client generated from FastAPI OpenAPI; React state for local UI | no global state library initially |
| Forms | Native + small validation helpers mirroring server rules | server remains authoritative |
| Testing | Vitest + Testing Library (unit), Playwright (e2e, a11y with axe) | Playwright was used ad hoc outside the repo; adding it is a later, approved dependency change |

## 5. Unified application and route map

The Stitch header uses `data-path` keys that define the intended information architecture. Proposed routes:

| Route | Stitch source | Purpose | Backend |
|---|---|---|---|
| `/` | homepage_landing | Marketing home, concierge prompt, how it works, occasions teaser | `/recommendations` (prompt hand-off) |
| `/assistant` | ai_gift_assistant | Conversational workspace | Phase 3 chat API (SSE) |
| `/recommendations` | *no export* (derive from assistant cards and reveal) | Ranked results, filter, sort, compare | `POST /recommend` (exists) |
| `/reveal` (state of `/recommendations`) | gift_reveal | Ceremony before results | same call, animation overlay |
| `/bundler` | studio tab 1 | Budget-bound bundles | Phase 6 `bundles` API |
| `/surprise` | *no export* | Novelty-weighted picks | Phase 6 |
| `/recipients`, `/recipients/[id]` | dashboard "Taste Dossiers" + assistant memory | Profiles, memory (consent) | Phase 5 |
| `/studio` | studio_gift_bundler | Card, wrap, seal, unboxing | Phase 7 |
| `/dashboard` | personalized_dashboard | Personal home | Phase 5 |
| `/wishlist` | dashboard "Saved Gifts" | Collections | extends `favorite_gifts` |
| `/occasions` | dashboard "Milestones", `reminders` | Calendar, reminders (consent) | Phase 6 |
| `/account`, `/login`, `/register` | `user-profile` | Auth, privacy, export, delete | Phase 5 |

Gaps: the export has **no** design for recommendations results, surprise me, recipient profile detail, wishlist page, occasions page, auth or account. These must be designed in Stitch, or composed from existing components by the design rules, before their implementation phases.

## 6. How the screens become one product

1. **Shell** (header, footer, command search, notification and wishlist icons, profile chip) from the shared Stitch header. Replace the 8-item bar with: primary links (Assistant, Discover, Studio, Dashboard) plus an overflow menu, and add the **missing mobile navigation** (drawer).
2. **Entry:** home's concierge prompt and shortcut chips start an assistant session or a recommendation request.
3. **Core loop:** profile → candidates → **gift reveal ceremony** → results board (the reveal's three cards become the first "tier" of a results grid) → select for box → bundler → studio → save/wishlist.
4. **Memory loop:** the assistant's recipient chips and taste graph read and write recipient profiles; the dashboard dossiers are the same data.
5. **Time loop:** dashboard milestones and reminders drive "start a session for this occasion".
6. **Shared primitives:** one product card, one affinity gauge, one chip, one modal, one budget bar, used on every screen.

## 7. Design system implementation

- **Tokens** ported once into `app/globals.css` `@theme`: the full Material-style colour set from the Tailwind config (about 45 names), `--font-display`, `--font-sans`, radii (0.5/1/1.5/2/3 rem), spacing tokens, shadows and the glass surface recipes from `DESIGN.md`.
- **Type scale** as named utilities (`text-display`, `text-headline-lg`, `text-body-md`, `text-label-sm` ...) with the exact sizes, line heights and tracking.
- **Contrast policy** (from the audit): champagne `#D4AF37`, muted rose `#D8A47F` and coral `#E07A5F` are decorative or on-dark only; text uses `tertiary #735c00` / `secondary #7f5536`. Minimum text size 12 px (the export uses 9 to 11 px in places); `outline` used only for large text or non-text UI.
- **Dark stage** (plum) used for the reveal and modals, with champagne inner border.
- **Imagery:** Stitch images are remote AI-generated URLs. Do not hot-link them. Product imagery policy: catalogue "concept" items use a branded placeholder; real product images appear only when a provider supplies them (see Product Spec). Marketing imagery needs licensed or owned assets.

## 8. Motion system

Build on the existing token layer (`lib/motion-tokens.ts`) and **align it to the Stitch spec**:

| Token | Current (interim) | Stitch spec |
|---|---|---|
| micro | 0.2 s | 150 ms `ease-out` |
| standard | 0.35 s | 300 ms `cubic-bezier(.22,1,.36,1)` |
| complex | 0.6 s | 750 ms `cubic-bezier(.16,1,.3,1)` |
| ritual | n/a | 2400 ms staggered |
| spring | stiffness 220 / 420 | stiffness 180, damping 24, mass 1 |
| tilt | ±6° | ±14°, scale 1.04, perspective 600, glare |
| magnetic | 0.25, unclamped | 0.35, clamped ±18 px |

Rules: transform and opacity only; `MotionConfig reducedMotion="user"` plus explicit simplified variants; tilt and magnetic only on `(hover:hover) and (pointer:fine)`; no continuous background motion except status dots; shimmer defined in CSS (the export's keyframe is missing) and disabled under reduced motion; the reveal is skippable with Escape, is gated by data readiness (never delays results beyond the request), and degrades to a 250 ms fade for reduced motion. Exit animations for route changes remain out of scope (App Router limitation, enter-only transitions via `template.tsx`).

Audio ("Spatial Foley") is **not** in scope; if added later it is opt-in, off by default, with captions-equivalent text.

## 9. State of the existing `frontend/`

Built before Stitch was available. What happens to it:

| Part | Action |
|---|---|
| `lib/motion-tokens.ts`, `components/motion/*` (FadeIn, SlideIn, StaggerContainer/Item, RevealOnScroll, AnimatedCounter, TextReveal, MagneticButton, AnimatedCard, AnimatedModal, AnimatedTabs, SmoothAccordion, AnimatedTooltip, ChatMessageAnimation, TypingIndicator, StreamedText, SuggestionChips, VoiceWaveform, LoadingAnimation, AnimatedNavigation, PageTransition) | **Keep**; retune values to the Stitch tokens; restyle |
| `app/api/recommend/route.ts` (server-side proxy, key never in browser) | **Keep**; extend |
| `lib/wishlist.ts` (localStorage) | **Keep as interim**; replaced by the server wishlist after accounts |
| `components/gift/GiftReveal.tsx` (SVG box, data-gated, skippable) | **Rework** to the 5-stage plum stage |
| `components/gift/ProductCard.tsx`, `DiscoverFlow.tsx` | **Rework** to the Stitch card (image area, affinity badge, rationale, actions) |
| Colours, Geist font, Lucide icons, page layouts, Preview pages (chat/studio/dashboard) | **Replace** per Stitch |
| `PreviewBanner` | Keep until each feature has a real backend; remove per feature |

## 10. Security architecture (carried forward)

- Secrets only in server-side env (`frontend/.env.local` is git-ignored; `.env.example` provided). The browser bundle was verified not to contain the key.
- BFF proxy validates size and JSON, maps errors to generic messages, never forwards stack traces.
- Phase 5 auth: Argon2id (already in `security.py`), httpOnly Secure SameSite cookies, CSRF token, lockout and rate limits, RBAC, ownership checks (404 for non-owners), account export and delete.
- Next.js response headers already set (nosniff, frame deny, referrer policy, permissions policy). To add: **Content-Security-Policy** (nonce-based, `connect-src` limited to same origin, `img-src` limited to own host and approved image CDNs), HSTS when HTTPS is enforced.
- Upload handling (Phase 7): server-side validation, re-encoding, private storage.
- No third-party runtime calls from the page (fonts self-hosted, no CDN Tailwind, no hot-linked images).
- Dependency policy: `npm audit` and `pip-audit` clean before each phase gate (the current scaffold has 0 production vulnerabilities).

## 11. Testing strategy

| Layer | Tools | Gate |
|---|---|---|
| Backend | existing 32 unittest tests, extended per feature | green before every phase |
| Frontend unit | Vitest + Testing Library | motion components render and honour reduced motion |
| E2E | Playwright (desktop, mobile touch, reduced motion) | flows: search → reveal → results → wishlist, assistant, dashboard |
| Accessibility | axe in Playwright, keyboard-only runs, contrast checks | no serious violations; focus order and dialog behaviour verified |
| Visual | Playwright screenshots against the Stitch PNGs at 1280 and 390 px | reviewed manually; not pixel-exact |
| Performance | Lighthouse CI, bundle budget, long-task and layout-shift checks | LCP, CLS and INP budgets set after baseline |
| Security | pytest-style IDOR tests per endpoint, header checks, rate-limit tests, secret scan, dependency audit | no high or critical open |

## 12. Deployment preparation

- Containers for `frontend` (Next standalone output) and `api`; reverse proxy with TLS and HSTS; same-site cookies require same registrable domain.
- Environment validation at start-up; separate dev, staging and production configs; `GIFTBRO_ENV=production` disables API docs.
- PostgreSQL + backups with a tested restore (see Database Design).
- Observability: structured logs with redaction, health/readiness, error tracking, LLM latency and cost metrics.
- Streamlit stays deployable until the cutover criteria in the Migration Plan are met.

## 13. Decisions

**Resolved by the owner**
- Unsupported claims: removed or corrected (README, Streamlit UI and Next.js UI updated; see `docs/GIFTBRO_2_0_DECISIONS.md`).
- Commerce: checkout, orders, courier, delivery, shipping and payments are excluded; discovery, recommendations, comparison, wishlists, bundles and verified retailer links are kept.
- Canonical design folder: `design-reference/stitch_giftbro_ai_platform_design/`; duplicate verified identical, nothing deleted.
- Services on ports 8501, 8000 and 3000 stay up.

**Still open (need your answer)**

1. **Seventh design:** is a screen missing from the export (the folder has 5 unique screens plus the design system), or was the duplicate unintended?
2. **Icons:** Material Symbols (match Stitch) or Lucide?
3. **Imagery:** approve placeholders for catalogue items now and licensed/owned images for marketing; do not use the hot-linked Google-hosted images.
4. **Motion-Primitives:** provide the install docs/registry commands (the site blocked automated access), or approve building solely on `motion/react` for now.
5. **Unsupported claims:** confirm they are removed or replaced with true statements (see the audit, section 5.3).
6. **Missing screens:** results, surprise-me, recipient detail, wishlist, occasions, auth, account: design in Stitch first, or compose from existing components?
7. **Commerce:** confirm Order/Courier/Delivery UI is excluded from 2.0.
8. **Duplicate folder:** approve removing or git-ignoring the byte-identical nested copy and deciding whether `design-reference/` is committed.
