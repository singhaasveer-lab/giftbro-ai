# GiftBro 2.0 — Implementation Roadmap

Status: DRAFT for approval. Each phase ends at a gate: deliverables done, acceptance criteria met, security checks passed, and your sign-off before the next phase. Durations are deliberately not estimated here; they depend on team size and the decisions below.

## Decisions needed before Phase 2

1. Frontend: Next.js (recommended) or Vite SPA.
2. Production database: PostgreSQL + pgvector (recommended) or stay on SQLite.
3. Hosting target and expected user volume.
4. Catalogue strategy and any retailer/affiliate programme (Phase 4 depends on this).
5. Reminder channel and consent wording.
6. Owner account for legacy data (claim flow).

## Phase 0 — Audit and architecture assessment (this session, done)
Deliverables: five planning documents in `docs/`.
Acceptance: codebase inspected, findings recorded, risks listed, nothing migrated.
Findings: Streamlit app with logic mixed into the UI; synthetic catalogue; no users; security baseline already hardened (32 tests passing).

## Phase 1 — Product requirements and technical architecture
Deliverables: approved product spec, architecture, schema, API contract; design tokens brief for Google Stitch; test strategy; definition of "verified" vs "concept" products.
Acceptance: all open decisions above answered; written sign-off.

## Phase 2 — Database design and backend foundation
Deliverables: SQLAlchemy models + Alembic migrations; settings module; structured logging with redaction; error envelope; request IDs; repository layer; backup/restore scripts; legacy import dry-run.
Acceptance:
- Migrations apply and roll back on a copy of `giftbro.db`; row counts match (history 51, favorites 2 at time of writing).
- Existing `/recommend`, Streamlit app and 32 tests still pass.
- Backup restore drill succeeds.
Security: no secrets in logs; `.env.example` updated; dependency audit clean.

## Phase 3 — Conversational AI and recommendation intelligence
Deliverables: intent extraction (structured output); conversation state; tool-calling orchestrator; hybrid retrieval (lexical + embeddings); filter/rank/rerank/explain pipeline; refine and alternative-finder actions; SSE streaming endpoint; deterministic fallback.
Acceptance:
- 100% of returned items respect budget and avoid-list (property tests).
- Chat never returns a product not in the catalogue (closed-world test with adversarial prompts).
- Explanations validated against stored facts in automated tests.
- Existing engine used as regression oracle: top-N overlap and score parity reports.
- Gemini outage simulated; system degrades without errors.
- Prompt-injection test set passes.

## Phase 4 — Dynamic product discovery and personalization
Deliverables: product store and provider interface; CSV provider; at least one real provider if terms and access are confirmed (otherwise feed-import tooling only); freshness/TTL handling; embedding index builder; provider health; admin refresh.
Acceptance: provenance fields populated on every product; stale items demoted; provider outage falls back to CSV; no scraping code in repo; terms for each provider documented.

## Phase 5 — Authentication, accounts and dashboard (backend + minimal UI hooks)
**Status (2026-11-22): implemented locally, see `docs/ACCOUNTS.md`. Remaining: legacy-claim UI is limited, no e-mail verification or password reset, consent wording is a draft.**
Deliverables: register/login/logout/session, Argon2id, lockout, CSRF, RBAC; consent management; recipient profiles, traits and memory CRUD; account export and deletion; legacy claim flow; dashboard endpoint.
Acceptance: IDOR tests on every object endpoint (other user gets 404); admin routes rejected for non-admins; password and session tests; memory off by default; deletion verified across all tables.

## Phase 6 — Wishlist, calendar, comparison and gifting tools
Deliverables: wishlists/collections (legacy favorites migrated); occasions and reminders with consent; compare; bundler; budget optimizer; Surprise Me; quiz; group gifting skeleton (no payments).
Acceptance: bundle `total ≤ budget` asserted in property tests with exact integer arithmetic; optimizer beats a cheapest-first baseline on suitability in a fixed evaluation set; reminders respect timezone and consent; contributions ledger holds no payment data.

## Phase 7 — Image intelligence, voice and Studio
Deliverables: secure upload pipeline; image analysis (themes/categories only); message generator; card, wrapping and presentation concepts; optional voice input (browser first) and optional text-to-speech.
Acceptance: upload fuzzing (wrong types, oversize, polyglots, path tricks) rejected; EXIF stripped; no person identification; features work only with consent; all optional features can be disabled.

## Phase 8 — Modern frontend and UI/UX
Deliverables: Next.js app implementing the Stitch designs; design tokens; typed API client; pages for chat, results, compare, wishlist, calendar, dashboard, studio, quiz, profile/privacy; accessibility pass.
Acceptance: parity checklist against Streamlit passes; WCAG 2.2 AA checks on key flows; responsive at 360 px; CSP and cookie settings verified; Streamlit retirement criteria met (then retired only on your approval).

## Phase 9 — Motion system and interaction polish
Deliverables: motion component library (PageTransition, FadeIn, SlideIn, StaggerContainer, AnimatedCard, MagneticButton, AnimatedModal, RevealOnScroll, AnimatedCounter, GiftReveal, ChatMessageAnimation, LoadingIndicator); reduced-motion support; layout transitions.
Acceptance: transform/opacity-only animations; no layout shift; reduced-motion honoured; keyboard navigation intact; frame-rate and bundle-size budgets met on a mid-range mobile profile.

## Phase 10 — Integration, security and performance testing, deployment preparation
Deliverables: end-to-end tests; load tests; full security re-audit (OWASP Top 10, dependency, secret scan, headers, rate limits, upload and LLM abuse); containerisation; staging; monitoring and alerting; backup automation; runbooks; cost report.
Acceptance: no critical or high findings open; restore drill passed; rollback rehearsed; cost per active user measured, not assumed; go-live checklist signed.

## Cross-cutting rules for every phase
- Keep existing tests green; add tests with each feature.
- No destructive migration, history rewrite, commit or push without your explicit approval.
- Secrets only in environment variables; secret scan before every handoff.
- Feature flags for P3 features so they can be disabled.
- Update these documents when decisions change.

## Dependency map (simplified)
Phase 2 → 3 and 5 → 4 and 6 → 7 → 8 → 9 → 10. Phase 3 can start on the CSV catalogue before Phase 4 finishes; Phase 8 design work (Stitch) can run in parallel from Phase 1 onward.

## Risk register (top items)
Synthetic catalogue limits "discovery" until Phase 4 sources are secured; Gemini availability and cost (503s and token truncation already observed); privacy/legal review for memory and images; scope (P3 features are the first to cut); dual-frontend drift during transition.
