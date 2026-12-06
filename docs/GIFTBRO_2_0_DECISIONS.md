# GiftBro 2.0 — Decisions Record

Recorded decisions from the project owner, what was done about each, and what remains open. Nothing here involves commits, pushes or remote changes.

## 1. Claims and documentation

**Decision:** remove unsupported product claims, fabricated statistics and unverified statements; descriptions must match what is implemented.

### 1.1 Claims found and corrected in the shipped code

| Where | Claim found | Problem | Now |
|---|---|---|---|
| Streamlit home stat | "9 Ranking signals" | The engine has **8** weighted signals | Computed from the code (`len(WEIGHTS)`), shows 8, labelled "Weighted ranking signals" |
| Streamlit home stat | "2,000+ Gift candidates" | Hard-coded; the catalogue is 2,016 rows but only about 1,150 distinct names, and it is example data | Computed from the CSV (2,016), labelled "Catalogue entries (examples)" |
| Streamlit home stat | "ML + AI / Hybrid intelligence" | The engine is TF-IDF similarity plus rules, not a trained model | "TF-IDF + Gemini / Ranking + optional AI text" |
| Streamlit home badge | "SYSTEM READY" | Decorative status that reflects nothing | Removed |
| Streamlit home headline | "Find the perfect one" | Unverifiable superlative | "Find a thoughtful one" |
| Streamlit "How it works" | "A gift recommender with a brain" / "machine-learning ranking" | Overstates the method | "you can inspect"; "TF-IDF text similarity and rule-based signals" |
| Streamlit buttons | "Shop this gift", "Shop on Amazon", "Shop", "Compare online" | They open **search pages**, not verified product links | "Search on Amazon", "Search online", "Search Google Shopping", and so on |
| Streamlit home | (missing) | Users could assume live products | Caption: the catalogue is example data, prices and availability are not verified, shopping buttons open search pages |
| Next.js hero | "AI-assisted gift ranking", "The right gift, found in a minute." | Unverifiable promise; ranking is not AI | "Explained gift ranking", "Gift ideas, ranked for the person you are buying for." |
| Next.js | "Find my perfect gift" | Superlative | "Find gift ideas" |
| Next.js home | "A conversational assistant that learns what they like" | Not implemented | "planned ... interface preview only; nothing is generated or remembered yet" |
| README | "ranks **real** catalogue items", "Real Catalogue Candidates", "Machine Learning handles retrieval and ranking", "ML Ranking" | The catalogue is example data; no trained model | Reworded; example-data warning added at the top |
| README | unclosed code fences | Rendering bug | Fixed |
| README | (missing) | Implementation status, limits, security notes, scope | Added "What is implemented", "Out of scope", "Running locally", "Security notes", "Tests" |

### 1.2 Claims in the Stitch exports (not shipped; must not be copied)
"98% Affinity", "99% Resonance", "Tier 3 Concierge", "Curated 14 Gifts", "Concierge SLA: Immediate", "256-bit Encrypted Persona", "100% Private Memory Vault", "Zero-Data Resale Guarantee", "Free 14-day Curations", "Zero Waste Packaging", "blind delivery / discreet shipping", "W3C Motion Compliant", "© 2025 GiftBro AI Inc.", named people and portraits, and every product price and name. Details in `docs/STITCH_DESIGN_AUDIT.md` section 5.3.

### 1.3 Standing policy
Counts are computed. Planned features are labelled "planned" or "interface preview". Privacy and security statements are published only after they are implemented and verified. Mock data on preview screens is labelled "sample".

### 1.4 Preview screens in the Next.js app (still contain sample data, all labelled)
Assistant (scripted sample conversation), Studio (placeholder tabs), Dashboard (sample recipients, activity and occasions; the wishlist tab is real and browser-local). Each carries an "Interface preview" notice and is slated for replacement as its backend is built.

## 2. Commerce scope

**Excluded from 2.0:** shopping-cart checkout, order processing, courier management, delivery tracking, shipping management, payment processing.
**Retained:** product discovery, recommendations, comparisons, wishlists, gift bundles, verified external retailer links.

Applied in the documents: Product Spec 7 and 7.1 (retailer link policy: a "product" link requires an allow-listed HTTPS domain and a stored verification timestamp, otherwise it is labelled "Search on <store>"); Database Design (no cart, order, payment or delivery tables; link provenance columns); API Design (no commerce endpoints; `retailer_link` object); Component Map (`RetailerLink` replaces commerce buttons; the Stitch "Order Prepared Hamper" action is removed); Migration Plan section 8.

## 3. Duplicate design folders

**Canonical location (owner-designated):** `design-reference/stitch_giftbro_ai_platform_design/`.

Verification performed (read-only):
- Candidate duplicate: `design-reference/stitch_giftbro_ai_platform_design/stitch_giftbro_ai_platform_design/` (nested).
- 12 files on each side, 8,392,261 bytes each, no file on only one side.
- `diff -rq`: no differences. SHA-256 manifests identical for all 12 files.
- No other copies of the Stitch export elsewhere in the project (excluding `venv/`, `node_modules/`, `.git/`).
- Inside the canonical folder, `giftbro_ai_homepage_landing/code.html` and `giftbro_ai_personal_gifting_intelligence/code.html` are identical (same SHA-256).

**Status:** the nested folder is an exact duplicate. **No file has been deleted, moved or modified.** All original exports are preserved. Removing the nested copy is optional and would happen only on your explicit instruction. Code and documentation reference only the canonical path.

## 4. Git and design references

- `design-reference/` stays available locally. It is currently untracked and not ignored.
- No commits, pushes, pull requests or remote changes were made. `.env`, `frontend/.env.local` and `giftbro.db` are git-ignored; secrets were never printed.
- Open choice (yours): whether `design-reference/` (about 17 MB) is eventually committed or ignored. Nothing was changed to decide this for you.

## 5. Existing applications preserved

| Service | Port | State |
|---|---|---|
| Streamlit app | 8501 | running throughout; picks up the corrected copy on the next page load (no restart) |
| Python API | 8000 | running throughout, not restarted |
| Next.js frontend | 3000 | **restarted once, briefly**, solely to publish the corrected copy (a rebuild is required for source changes); back up and verified on all five pages |

Database: `giftbro.db` untouched by this work (51 history rows, 2 favorites at last check). Backend engine, API and tests unchanged by the copy corrections.

## 6. Pre-migration package (what you asked to see before the full frontend migration)

| Required | Where |
|---|---|
| Final architecture | `docs/GIFTBRO_2_0_FRONTEND_ARCHITECTURE.md` (and `GIFTBRO_2_0_ARCHITECTURE.md`) |
| Complete component map | `docs/GIFTBRO_2_0_COMPONENT_MAP.md` |
| Database migration strategy | `docs/GIFTBRO_2_0_MIGRATION_PLAN.md` section 7; schema in `GIFTBRO_2_0_DATABASE_DESIGN.md` |
| Backend integration plan | `docs/GIFTBRO_2_0_MIGRATION_PLAN.md` section 6; contracts in `GIFTBRO_2_0_API_DESIGN.md` |
| Security considerations | `docs/GIFTBRO_2_0_FRONTEND_ARCHITECTURE.md` section 10; `GIFTBRO_2_0_ARCHITECTURE.md` section 9 |
| Implementation phases | `docs/GIFTBRO_2_0_MIGRATION_PLAN.md` section 2 (phases A to J); `GIFTBRO_2_0_IMPLEMENTATION_ROADMAP.md` |

## 7. Still open (needs your answer before the relevant phase)

1. **Missing designs:** the export has five unique screens. Results, surprise-me, recipient detail, wishlist, occasions, auth and account screens are not designed. Design them in Stitch, or approve composing them from existing components.
2. **Icon set:** Material Symbols (matches Stitch) or Lucide (already installed).
3. **Imagery:** placeholders for catalogue items, licensed or owned images for marketing; the Google-hosted images in the exports are not to be hot-linked.
4. **Motion-Primitives docs:** the site blocked automated access (HTTP 403); provide the install page text, or approve building on `motion/react` alone.
5. **Production database and hosting** (PostgreSQL + pgvector recommended).
6. **Approval to proceed** to Phase A (design foundation) of the Migration Plan.
