# GiftBro 2.0 — Technical Architecture

Status: DRAFT for approval. Nothing here has been implemented or migrated.

## 1. Current architecture (verified)

```
Browser ── Streamlit (app.py, reruns whole script per click)
              ├─ recommender.py   TF-IDF + rule scoring, reads gifts.csv each call
              ├─ ai_coach.py      deterministic text
              ├─ gemini_service.py  optional LLM enrichment (google-genai)
              ├─ database.py      SQLite: recommendation_history, favorite_gifts
              └─ security.py      escaping, rate limiter, Argon2id, API-key check
FastAPI (api.py)  POST /recommend  → same recommender + coach + DB
```

Observations that drive the design:
- `recommend_gifts` reloads and re-vectorises the whole CSV on every request. Fine at 2k rows, wasteful beyond that.
- Business logic (validation, rate limits, Gemini calls, DB writes) lives partly inside `app.py`. A new frontend needs it behind the API.
- No user model: history and favorites are global.
- Hard constraints already exist and work (budget, avoid-list, exclusions). They are reused.

## 2. Streamlit vs Next.js

| Criterion | Keep Streamlit | Next.js + React + TS + Tailwind |
|---|---|---|
| Motion-Primitives, Motion layout/exit animations, gift reveal | Not possible | Native fit |
| Streaming chat, typing indicator, chips | Limited (`st.write_stream`, no animation control) | Full control (SSE) |
| Design-first workflow with Google Stitch | Poor fit | Good fit (HTML/Tailwind-style output maps to components) |
| Auth, sessions, per-user data | Weak primitives, whole-script reruns | Standard cookie sessions |
| Voice, image upload, drag/drop, modals | Awkward | Standard |
| Dev speed for new features | Fastest for forms | Slower start, faster at scale |
| Migration cost | none | Rebuild 7 pages and add API routes |

Recommendation: **React frontend; Next.js (App Router) rather than plain Vite SPA.** Reasons:
the 2.0 scope includes shareable group-gift links and a marketing/landing surface, which benefit from
server rendering and route-level layouts. If you would rather minimise moving parts, a Vite SPA is a
valid fallback; the API design is identical either way.

**Strategy: strangler, not big-bang.** Streamlit keeps running until the new frontend reaches
feature parity. Both use the same FastAPI backend and database during the transition.

## 3. Recommended target architecture

```
Next.js (TS, Tailwind, Motion, Motion-Primitives, Lucide)
   │  HTTPS, httpOnly session cookie, CSRF token, SSE for chat
   ▼
FastAPI (modular monolith)
   ├─ auth        accounts, sessions, RBAC, rate limits
   ├─ profiles    recipients, preferences, memory, consent
   ├─ catalog     product store, provider adapters, freshness
   ├─ retrieval   embeddings + lexical index
   ├─ ranking     hard filters → score → rerank → explain
   ├─ assistant   conversation state, tool-calling orchestrator
   ├─ gifting     bundler, optimizer, compare, wishlist, calendar, groups
   ├─ studio      messages, card/wrap concepts, image analysis
   └─ jobs        reminders, catalogue refresh, retention purge
   │
   ├─ PostgreSQL (+ pgvector)      ← production
   ├─ Redis (optional)             rate limits, cache, job queue
   └─ Gemini API                   chat, embeddings, vision, structured output
```

A **modular monolith** is deliberate: one deployable, clean module boundaries, no premature microservices.

## 4. Data layer: SQLite vs PostgreSQL

- SQLite is adequate for the single-user Streamlit app and for local development.
- 2.0 adds multi-user writes, background jobs (reminders), vector search and group collaboration.
  SQLite has a single writer and no native vector type. PostgreSQL + `pgvector` is the recommended
  production database. Final choice depends on hosting and expected scale (open question).
- Development can stay on SQLite behind a repository layer (SQLAlchemy 2.x + Alembic) so the same
  code runs on both. Vector search in SQLite dev mode uses brute-force cosine over a NumPy matrix,
  which is fine at catalogue sizes under about 100k rows.
- Migration and backup procedure: see the Database Design doc §6.

## 5. AI recommendation architecture

```
USER REQUEST
   ↓ 1 CONVERSATION UNDERSTANDING   LLM → structured intent (JSON schema)
   ↓ 2 RECIPIENT PROFILE            merge: stored profile + approved memory + this chat
   ↓ 3 CANDIDATE RETRIEVAL          hybrid: embeddings (semantic) ∪ BM25/TF-IDF (lexical) ∪ rule recall
   ↓ 4 HARD FILTERS (code only)     budget, availability, region, avoid-list, already-owned, excluded
   ↓ 5 INTELLIGENT RANKING          weighted features (existing signals + semantic + novelty + value)
   ↓ 6 AI RERANK (bounded)          LLM may reorder the top K only; cannot add items or change prices
   ↓ 7 EXPLANATION                  generated from stored facts + score breakdown, validated
   ↓ PERSONALIZED RECOMMENDATIONS
```

Design rules:
1. **Separation of constraints and taste.** Steps 4 and 5 are deterministic and unit-tested. The LLM never decides whether something is within budget.
2. **Tool-grounded chat.** The assistant answers through tools: `search_gifts`, `refine`, `compare`, `build_bundle`, `get_profile`, `save_to_wishlist`. If a tool returns nothing, the assistant says so.
3. **Closed-world output.** The LLM may only reference product IDs returned by tools. Responses are validated; any unknown ID or price mismatch causes the response to be rejected and regenerated from the deterministic template.
4. **Explanations** cite fields (category, tags, occasion, price, score components). A post-check verifies every cited fact against the product record.
5. **Reuse.** The existing scoring functions become the "feature extractors" of step 5; weights move to config. The current `recommend_gifts` stays as the offline/fallback path and as the regression oracle.
6. **Embeddings.** One vector per product (name + category + tags + description), stored with model name and version, so a model change triggers a controlled re-index. Query embeddings cached.
7. **Bundler / optimizer.** Pure code: bounded knapsack or beam search on (suitability + value), category-complementarity constraint, exact integer-paise arithmetic, total ≤ budget asserted before return. The LLM only writes the description.
8. **Surprise Me** raises the novelty term and lowers popularity/category-prior terms, still under hard filters.
9. **Fallbacks.** Gemini down → deterministic engine and templated explanations; embeddings unavailable → lexical retrieval only.

## 6. Dynamic product discovery

```
Provider adapters (interface)            Product store
 ├─ CsvCatalogProvider   (existing)  ──▶  products(source, source_id, price, currency,
 ├─ FeedProvider (CSV/XML/JSON feeds)      availability, url, image, last_verified_at, raw_meta)
 ├─ AffiliateProvider (per network)        + product_embeddings
 └─ RetailerApiProvider (authorized)       + provider health / freshness
```

Rules:
- Only official APIs, licensed feeds or affiliate catalogues. **No scraping.** Each provider records the terms it operates under.
- Each product stores `source`, `source_id`, `last_verified_at`, `availability`, `price`, `currency`. Stale records (configurable TTL) are demoted or hidden and never shown as "in stock".
- Purchase links are produced only from provider-supplied URLs. The current "Amazon/Google search" buttons are search links, not product links, and stay labelled as searches.
- Existing CSV rows are imported as `source = "seed_catalogue"`, `kind = "concept"`.
- Provider failures are isolated per provider (timeouts, circuit breaker); the system falls back to the remaining sources.

External programmes and their terms, quotas and costs must be confirmed before implementation (see §10).

## 7. Frontend structure (design-first compatible)

- Google Stitch output is treated as a design reference. Tokens (colour, type, radius, shadow, spacing) are captured in a `tokens` file so visual changes do not require component rewrites.
- Component layers: `ui/` (primitives) → `motion/` (reusable animation wrappers) → `features/` (chat, results, wishlist, calendar, studio) → `app/` routes.
- Motion components: PageTransition, FadeIn, SlideIn, StaggerContainer, AnimatedCard, MagneticButton, AnimatedModal, RevealOnScroll, AnimatedCounter, GiftReveal, ChatMessageAnimation, LoadingIndicator. Global `MotionConfig reducedMotion="user"`; transform/opacity only.
- API access through one typed client generated from the OpenAPI schema.
- Motion-Primitives and Motion docs must be re-read at implementation time to confirm current APIs.

## 8. Infrastructure

| Concern | Plan |
|---|---|
| Config | Env vars validated at startup (pydantic-settings); no secrets in repo; `.env.example` maintained |
| Auth | Email + password (Argon2id), httpOnly SameSite cookie sessions, CSRF protection, optional OAuth later; RBAC roles `user`, `admin` |
| Rate limiting | Per-IP and per-user, stricter on login, chat, Gemini, image upload; Redis-backed in production |
| Logging | Structured JSON logs, request IDs, secret/PII redaction |
| Monitoring | Health/readiness endpoints, error tracking, LLM latency/cost/token metrics |
| Caching | Query-embedding cache, product-index cache, short-TTL recommendation cache keyed by profile hash |
| Errors | Typed error envelope; no stack traces to clients |
| Backups | Scheduled DB dumps, encrypted, restore tested |
| Deployment | Containers for API and web; staging environment before production |

## 9. Security carry-forward (state after the previous audit)

Already implemented and tested (32 tests): API-key auth with deny-by-default, rate limiting with 429,
HTML escaping on all dynamic HTML, server-side validation, generic error responses, CORS off by default,
security headers, docs hidden in production, localhost binding, dependency audit clean, Argon2id helper,
optional UI login with lockout and session expiry, parameterised SQL, input sanitisation.

New 2.0 requirements: accounts and RBAC; ownership checks on every object (IDOR tests per endpoint);
CSRF; secure file upload (type sniffing, size cap, re-encode, EXIF strip, no execution, private storage,
malware scanning if available); LLM-specific controls (prompt-injection handling for user text and uploaded
images, tool allow-lists, output validation, spend caps per user); consent and deletion endpoints;
audit log for admin actions; HSTS once HTTPS is enforced.

## 10. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Catalogue is synthetic; no real products | "Dynamic discovery" has nothing real to discover | Phase 4 begins with provider/terms validation; label concept items |
| Hallucinated products or prices | Trust loss | Closed-world tools, output validation, deterministic fallback |
| Gemini cost, latency, 503s (observed in this project) | Slow or failing chat | Timeouts, model fallback, caching, per-user caps, graceful degradation |
| Thinking-token truncation of JSON (observed) | Silent failures | Large output budgets, schema validation, retry |
| Privacy exposure from memory and images | Legal and trust | Explicit consent, minimal retention, deletion, no training use, regional law review |
| Migration regressions | Lost data | Backups, additive migrations, regression suite using current recommender as oracle |
| Scope size (20 features) | Delays | Strict phase gates; P3 features are cut first |
| Group gifting and payments | Fraud, compliance | No payments in 2.0; contribution ledger only |
| Image/voice abuse | Malware, cost | Upload hardening, quotas, optional features |
| Prompt injection via user text/images | Data leakage, tool misuse | Tool allow-list, no secrets in context, output validation |
| Streamlit/Next.js dual maintenance | Drift | Strangler plan with a fixed cutover criterion |

## 11. External requirements to verify (nothing below has been verified)

Pricing, quotas and terms change; confirm each from official sources before committing.

| Need | What to verify |
|---|---|
| Gemini API | Current model names, rate limits, pricing for chat, embeddings and vision; data-use terms; regional availability |
| Embeddings | Model, dimensionality, price per token, batch limits |
| Retailer or affiliate programmes (e.g. India-focused marketplaces) | Eligibility, API access, permitted data use, caching rules, attribution, commission and cookie terms |
| Product feeds | Licensing, refresh cadence |
| Email provider (reminders) | Price, sending limits, deliverability, consent rules |
| Hosting and PostgreSQL | Managed pricing, backups, pgvector support |
| Speech | Browser Web Speech API support and privacy behaviour; any cloud STT/TTS pricing |
| Error tracking / monitoring | Free-tier limits |
| Legal | India DPDP Act obligations, consent text, retention, minors' data |
