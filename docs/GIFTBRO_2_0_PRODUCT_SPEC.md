# GiftBro 2.0 — Product Specification

Status: DRAFT for approval. No implementation has started.

## 1. Vision

GiftBro evolves from a form-driven recommender into an AI-powered personal gifting
intelligence platform built on three pillars:

| Pillar | Meaning | Main features |
|---|---|---|
| DISCOVER | Find unique, relevant gifts | Hybrid recommender, product discovery, Surprise Me, alternatives, image discovery, quiz |
| UNDERSTAND | Know the recipient (with consent) | Conversational assistant, recipient profiles, gift memory, voice |
| CREATE | Make the gift thoughtful | Bundler, budget optimizer, message generator, AI Studio, group gifting |

## 2. Baseline (verified in the current codebase)

| Capability | Today |
|---|---|
| UI | Streamlit, one 2,000-line `app.py`, 7 pages (home, discover, results, detail, saved, history, how) |
| Recommender | TF-IDF cosine + rule signals (interest, occasion, relationship, personality, style, personalization, budget), weights sum to 1.0, category diversity, avoid-list, exclusion list |
| Coach | Deterministic text generator (`ai_coach.py`) |
| Gemini | Optional enrichment of the top 5 candidates, structured JSON, model fallback chain, timeout |
| Data | `gifts.csv` (2,016 rows), SQLite `giftbro.db` (history 51 rows, favorites 2 rows) |
| API | FastAPI `POST /recommend` (API-key protected, rate limited) |
| Security | Hardened in the previous phase (see Architecture doc §9) |
| Users | None. Single-user, no accounts |

**Catalogue caveat (important).** `gifts.csv` is a synthetic seed catalogue: 1,152 distinct
names across 2,016 rows (many are "… - Edition N" variants), 18 distinct interest strings,
no image, no URL, no source and no verification date. Its prices are indicative, not
retailer-verified. 2.0 must therefore label these items "Concept / example" until a real
source supplies verified data, and must never present them as purchasable listings.

## 3. Personas

1. **Last-minute buyer** — knows a budget and a relationship, wants a good answer in 60 seconds.
2. **Thoughtful planner** — keeps recipient profiles, dates and memory, wants reminders.
3. **Group organiser** — coordinates a shared gift and tracks contributions.
4. **Creative gifter** — wants messages, card concepts, wrapping and presentation ideas.

## 4. Feature catalogue and priorities

Priority: **P0** foundation, **P1** core value, **P2** differentiating, **P3** optional/evaluate.

| ID | Feature | Priority | Phase | Depends on | Notes |
|---|---|---|---|---|---|
| A | Conversational assistant | P1 | 3 | B, C, F | Must call the real recommender through tools; never invent gifts |
| B | Hybrid recommendation engine | P1 | 3 | Product index | Retrieval → hard filters → ranking → rerank → explanation |
| C | Recipient personality profiles | P1 | 5 | Accounts | Dimensions in §5 |
| D | Explainable recommendations | P1 | 3 | B | Explanations only from stored facts |
| E | Dynamic product discovery | P1 | 4 | Provider adapters | CSV remains the fallback source |
| F | Gift memory | P1 | 5 | Accounts, consent | Opt-in, editable, deletable |
| G | Comparison mode | P2 | 6 | B | 2–4 items |
| H | Gift bundler | P2 | 6 | B, E | Exact budget arithmetic in code, not by the LLM |
| I | Surprise Me | P2 | 6 | B | Novelty-weighted ranking |
| J | Smart budget optimizer | P2 | 6 | H | Bounded knapsack on suitability, value score |
| K | Alternative finder | P2 | 3 | B | Cheaper, premium, personal, unusual, other category |
| L | Wishlist and collections | P1 | 6 | Accounts | Migrates existing favorites |
| M | Occasion calendar and reminders | P2 | 6 | Accounts, consent | Email/notification channel to be chosen |
| N | Group gifting | P3 | 6+ | Accounts | No payments; contribution tracking only; payment provider interface left as a stub |
| O | Image-based discovery | P3 | 7 | Upload hardening | Requires a multimodal model; see risks |
| P | Inspiration quiz | P2 | 6/8 | B | Produces a recipient profile |
| Q | Voice assistant | P3 | 7 | A | Browser Web Speech API first; optional |
| R | Personalized dashboard | P1 | 5 | Accounts | |
| S | Gift message generator | P2 | 7 | Gemini | Style × length × occasion |
| T | GiftBro AI Studio | P3 | 7 | S, H | Card concepts, wrapping, presentation |

## 5. Recipient personality model

Dimensions are stored as scores 0–1 so they can be blended and edited:
minimalist, romantic, adventurous, creative, luxury, technology, sentimental, practical.
The existing 14 UI personality tags map onto these (for example Techie → technology,
Classic → practical/minimalist). Users set them manually, by quiz, or from approved memory.
The model is a ranking signal only. It is never presented as a fact about a person.

## 6. Cross-cutting requirements

**Privacy and consent**
- Memory and profile learning are opt-in per recipient; default is off.
- Users can view, edit, delete any memory item, clear conversations, export and delete their account.
- Uploaded images are deleted after analysis unless the user chooses to keep them.
- No data is sent to a model provider that the user has not been told about.

**Honesty**
- Never fabricate products, prices, ratings, reviews, availability or purchase links.
- Every product shows its source, a last-verified timestamp and a "concept" or "verified" badge.
- Explanations cite stored fields only. If a fact is unknown, say so.

**Quality**
- Hard constraints (budget, availability, avoid-list) are enforced in code before any AI step.
- Responses stream, handle errors gracefully and degrade to the deterministic engine if Gemini is unavailable.
- Accessibility (WCAG 2.2 AA target), reduced-motion support, responsive down to 360 px.

## 7. Scope decisions (approved by the owner)

**Excluded from 2.0**
- Shopping-cart checkout.
- Order processing.
- Courier management, delivery tracking and shipping management.
- Payment processing and storing payment credentials. Group gifting records pledges and notes only; no money moves through GiftBro.
- Scraping any retailer site.
- Autonomous purchasing.
- Native mobile apps (the web app is responsive).

**Retained**
- Product discovery, recommendations and explanations.
- Product comparison.
- Wishlists and collections.
- Gift bundles (a planning artefact: a list of items and an exact total, not an order).
- **Verified external retailer links** (see 7.1).

### 7.1 Retailer link policy
- A link is shown as a **product link** only when it comes from a provider adapter or a curated record, is HTTPS, belongs to an allow-listed retailer domain, and has a stored `link_verified_at` timestamp within the freshness window.
- Anything else (for example the current Amazon and Google URLs built from a gift name) is labelled **"Search on <store>"**, never "Buy" or "Shop this gift".
- Outbound links use `rel="noopener noreferrer"`; affiliate links add `sponsored` and carry a visible disclosure.
- GiftBro does not display a price or "in stock" status unless a provider supplied it, with its timestamp.

### 7.2 Claims policy (approved by the owner)
- Remove unsupported product claims, fabricated statistics and unverified statements from the README, UI and documentation.
- Descriptions must match implemented functionality. Planned features are labelled "planned" or "interface preview".
- Counts and metrics shown in the UI are computed from data, never hard-coded.
- Privacy and security statements (encryption, "private vault", data-resale guarantees) are published only after they are implemented and verified.

## 8. Success measures (to be baselined, not assumed)

- Time to first recommendation in chat (target under 15 s including streaming start under 3 s).
- Share of recommendations whose price is within the stated budget (must be 100%).
- Share of explanations that reference only stored facts (checked by automated test).
- Opt-in rate and deletion-request completion time for privacy controls.

## 9. Open product decisions for the owner

1. Catalogue source strategy (see Architecture §6) and any affiliate programmes.
2. Currency and market: INR only at launch, or multi-currency?
3. Reminder channel: email, push, or in-app only?
4. Hosting target and expected user volume (drives the SQLite vs PostgreSQL decision).
5. Whether group gifting needs non-registered guests (guest links raise the security bar).
