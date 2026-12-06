# 🎁 GiftBro AI

**GiftBro AI is a conversational gift-discovery assistant. It asks a few questions, builds a search brief, suggests personalised gift ideas, and offers clearly labelled links to each store's own search page. The ideas are not verified product listings. No retailer is connected: the code can read live listings only with retailer credentials, which are not configured in this repository. The original Streamlit app still ranks an example CSV catalogue with TF-IDF and rules (legacy).**

Instead of asking an AI to invent gift ideas, GiftBro first ranks items from its own catalogue with a recommendation engine and then optionally uses Gemini to explain and personalize those items.

> **Important (legacy Streamlit app):** the bundled catalogue (`gifts.csv`) is **example data**, not live retailer listings. It has 2,016 rows (about 1,150 distinct names, many are numbered variants of the same idea). Prices and availability are **not verified**, there are no product photos, and the "shop" buttons open Amazon or Google search pages rather than verified product links.

---

## ✨ What is GiftBro?

Choosing a gift sounds simple until you actually have to choose one.

GiftBro turns that process into a structured recommendation workflow.

The user provides information about the recipient, including:

- Name / role
- Age
- Relationship
- Occasion
- Interests
- Personality
- Gift style
- Personalization level
- Budget
- Things to avoid
- Recommendation strategy

GiftBro then analyzes that profile against its gift catalogue and produces a ranked shortlist.

Gemini can then take that shortlist and generate personalized advice such as:

- Why the gift fits
- How to personalize it
- How to present it
- A message to include
- A final recommendation note

---

## 🚀 Why GiftBro?

GiftBro combines two different AI approaches in one recommendation pipeline.

**TF-IDF similarity plus rule-based scoring** (no trained model) handles retrieval and ranking.

**Gemini** (optional, requires an API key) handles generative personalization.

Instead of asking a language model to invent a gift from scratch, GiftBro
first finds relevant candidates from its catalogue and then uses Gemini to
explain and personalize those candidates. If Gemini is unavailable, the
ranked results and the built-in explanations still work.

```text
User Profile
      ↓
Candidate Filtering
      ↓
Ranking (TF-IDF + rule-based signals)
      ↓
Catalogue Candidates
      ↓
Gemini Personalization (optional)
      ↓
Personalized Recommendation
```
```

---

# 📸 Product Demo (legacy Streamlit app)

> These screenshots show the original Streamlit app and its example catalogue. They do not show the Next.js GiftBro 2.0 frontend.

## 🏠 Home

![GiftBro Home](assets/home.png)

---

## 🎯 Build a Gift Profile

![GiftBro Discover](assets/discover.png)

---

## 🎨 Fine-Tune Preferences

![Gift Preferences](assets/discover-details.png)

---

## 🧠 Recommendation Results

![GiftBro Results](assets/results-top.png)

---

## 🏆 Gift Picks

![GiftBro Picks](assets/results-picks.png)

---

## 🔍 Gift Details

![Gift Details](assets/results-details.png)

---

## ✨ Gemini Personalization

![Gemini Personalization](assets/gemini.png)

---

# 📦 Gift Catalogue

GiftBro uses a structured gift catalogue to generate recommendations instead of relying entirely on AI-generated ideas.

The catalogue contains gift information that can be evaluated by the recommendation engine and matched against user preferences.

This allows the system to:

- Recommend actual catalogue candidates
- Compare multiple gift options
- Rank recommendations
- Apply budget constraints
- Match gifts against interests and preferences
- Provide consistent recommendation results

---

# 🗂️ Project Structure

```text
                    USER PROFILE
                         │
                         ▼
                Candidate Filtering
                         │
                         ▼
              ┌─────────────────────┐
              │ Recommendation      │
              │      Engine         │
              └─────────────────────┘
                         │
              ┌──────────┴──────────┐
              ▼                     ▼
        TF-IDF Features       Context Signals
              │                     │
              ▼                     ▼
       Cosine Similarity      Occasion Match
                              Relationship Match
                              Interest Match
                              Personality Match
              │                     │
              └──────────┬──────────┘
                         ▼
                   Preference Signals
                         │
                         ▼
                    Budget Fit
                         │
                         ▼
                  Weighted Ranking
                         │
                         ▼
                Top Gift Candidates
                         │
                         ▼
                 FAST RESULTS
                         │
                         ▼
              Optional Gemini Layer
                         │
                         ▼
             Personalized Gift Advice
```

---

# ✅ What is implemented

| Area | Status |
|---|---|
| Ranking engine (TF-IDF cosine similarity + 8 weighted signals: semantic, interest, occasion, relationship, personality, style, personalization, budget) | Implemented |
| Hard budget filter (returns no results rather than over-budget gifts) and an avoid-list | Implemented |
| Built-in explanations and advice (deterministic, no AI call) | Implemented |
| Optional Gemini personalization (timeout, model fallback, per-session and global limits) | Implemented, needs `GEMINI_API_KEY` |
| Favorites and search history (SQLite, local, single user) | Implemented |
| Streamlit app | Implemented |
| FastAPI `POST /recommend` | Retired: answers 410 and stores nothing |
| Conversational live discovery (`discovery/`, `POST /discover/...`, Next.js `/discover`) | **Implemented and tested with mock retailer data only.** Amazon Creators API and Flipkart Affiliate API adapters are written from their documentation but have **never been run against the live services**. No retailer credentials are configured, so the app currently shows an "integration not connected" state. See `docs/GIFTBRO_2_0_LIVE_DISCOVERY.md`. |
| Gift ideas (`discovery/ideas.py`, the `ideas` field of every search turn, `dismiss_idea` action) | **Implemented and tested.** Generated suggestions drawn from the brief and kept strictly apart from real products: an idea has no price, stock, rating or product link, only links to each retailer's own search page, and the UI labels every one "Ideas, not product listings". Built-in lexicon, deterministic, no AI call. Honours exclusions; "Not for me" replaces an idea for the rest of the conversation. Useful today because no retailer is connected. |
| Resumable conversations (`GET /discover/conversations/{id}`, the page's `resume`, `frontend/lib/conversation-id.ts`) | **Implemented and tested.** Refreshing the page, or leaving and returning in the same tab, restores the chat, brief, products, ideas and dismissals, and refining carries on in the same conversation. The browser keeps only an opaque conversation id in `sessionStorage`; all conversation data stays in server memory, bound to the anonymous session that created it, for the existing two hours (resuming does not extend them). A backend restart or expiry ends a conversation (the page then starts fresh), and conversations are not saved across devices or browsers. See `docs/GIFTBRO_2_0_LIVE_DISCOVERY.md` section 5b. |
| Recipient intelligence (`discovery/profile.py`, `Accounts.discovery_profile`, the "Gifting for someone you've saved?" panel on `/discover`) | **Implemented and tested.** A signed-in person can choose one of their saved recipients, **review exactly what will be used**, and use it: saved relationship, traits and (only with the existing memory consent, on for the account and the recipient) likes, dislikes, allergies and things already owned pre-fill the brief. Saved dislikes become exclusions for real products and generated ideas ("Strong fragrances" excludes perfume, scented candles and incense). Occasion and budget are asked fresh, everything is editable, and the profile can be removed or switched. Nothing is read until the person chooses; notes, e-mail, birthday and age are never used. A profile conversation belongs to the account and the browser session, is forgotten on sign-out, consent withdrawal and deletion, and never reaches an AI model. Anonymous visitors see no change. See `docs/GIFTBRO_2_0_LIVE_DISCOVERY.md` section 5c. |
| Gift memory (`discovery/memory.py`) | **Implemented and tested.** After a conversation with a saved recipient, GiftBro proposes only explicit, reusable preferences (likes, dislikes, style, already owns); the person approves, edits or dismisses each. Nothing is saved automatically; temporary instructions, guesses, allergies and health details are never proposed. Needs both memory consents; deterministic, no AI. The current request overrides older preferences. |
| Gift history (`accounts/gifting.py`, Dashboard "Gift history") | **Implemented and tested.** The person's own record of planned, purchased and given gifts per recipient, with optional amounts they type; nothing is ever assumed purchased. Discovery flags ideas that look like a recorded gift (with a reason) and never removes them. |
| Wishlist (Dashboard "Wishlist", "Save to wishlist" in Discover) | **Implemented and tested.** Gift ideas, your own entries, Gift Studio concepts and bundles, each clearly labelled. **Not verified products**: no price, link or stock exists for them. Priorities, filters, search, grouping, duplicate prevention, and an explicit "move to gift history". |
| Gift Bundler (`/bundler`, `discovery/bundler.py`) | **Implemented and tested.** Complementary gift ideas for one budget using saved exclusions, history and wishlist ideas. Amounts are **suggested shares of the budget, not prices**, and never exceed it; your own prices and amounts paid are kept separate and totals are recomputed on the server. Save, edit, replace a gift, duplicate. |
| Gift Studio (`/studio`, `discovery/studio.py`) | **Implemented and tested.** Personal gift concepts (boxes, DIY, handmade, memory, experience, surprise, card, wrapping, plan) and editable messages. Deterministic templates, no AI; uses only what you type or an approved profile; never invents a memory. |
| Gift calendar (Dashboard "Calendar", `accounts/occasions.py`) | **Implemented and tested.** Birthdays, anniversaries, festivals, milestones and custom occasions; month, upcoming, timeline and past views; saved birthdays used only when you add them; optional **in-app** reminders (30/14/7/3/1 days) with snooze, dismiss and handled, off until you turn them on. No e-mail or push. "Plan a gift" pre-fills Discover (never searches by itself), the Bundler and the Studio. |
| Accessibility checks (`frontend/e2e/accessibility.spec.ts`) | **Automated checks only**, aiming at WCAG 2.2 AA: names, headings, contrast, zoom reflow, enlarged text, emulated forced colours, keyboard, focus, dialogs, tabs, announcements, reduced motion. No certification; screen-reader testing is still to be done ([checklist](docs/ACCESSIBILITY_MANUAL_CHECKLIST.md)). |
| Light and dark themes (`components/gb/ThemeCord.tsx`, `lib/theme.ts`) | **Implemented and tested.** A vintage pull-cord switch in the header (click, tap, Enter, Space or a short drag) and a menu with Dark, Light and System. Follows the device until you choose; only `giftbro-theme` is stored in the browser; applied before the first paint. Dark mode redefines the same colour tokens, so every screen follows. |
| Next.js frontend in `frontend/` | **In progress.** Done: the GiftBro 2.0 design system (`DESIGN.md`), the homepage with its generative sculpture, conversational discovery at `/discover`, editorial price comparison built only from backend-supplied prices, and the Unfolding Gift Reveal that plays when the backend returns recommendations. It has been verified against mock retailer data only. The old catalogue flow at `/discover/legacy` is retired and redirects to `/discover`. `/studio`, `/bundler` and the account `/dashboard` are now real (no sample data); reminders outside the app (e-mail or push), shared wishlists and any retailer or purchase feature are **not** built. `/chat` is an unlinked preview. |

## 🚫 Out of scope

GiftBro does not provide shopping-cart checkout, order processing, courier or delivery management, shipping, or payment processing, and none is planned for 2.0. Product discovery, recommendations, comparisons, wishlists, gift bundles and verified external retailer links are in scope; only links that come from a verified source will be presented as product links.

---

# 🛠️ Running locally

Requirements: Python 3.13, Node.js (for the optional Next.js frontend).

```bash
python -m venv venv
venv\Scripts\activate            # Windows
python -m pip install pip==26.2.1  # a new environment ships an older pip with known vulnerabilities
pip install -r requirements.lock   # exact, tested versions of every package (requirements.txt lists the direct dependencies)
```

Keep the project in a folder that cloud-sync tools (OneDrive and similar) do not sync: they hold your `.env` and databases, and they break Playwright's test discovery.

Create a `.env` file from `.env.example` and fill in your own values. Never commit `.env`.

```bash
# Streamlit app (http://localhost:8501)
streamlit run app.py

# API (http://127.0.0.1:8000); requires GIFTBRO_API_KEYS in .env.
# Rate limiting needs GIFTBRO_SESSION_SECRET only in production; in development a public dev secret is used (with a warning).
uvicorn api:app --host 127.0.0.1 --port 8000

# Optional Next.js frontend (http://127.0.0.1:3000)
cd frontend
copy .env.example .env.local       # add GIFTBRO_API_KEY (server-side only)
npm ci                             # exact versions from package-lock.json
npm run build
npm run start
```

## 👤 Accounts (local, optional)

Visitors can still use GiftBro without signing in. An optional account keeps recipient profiles, preferences and privacy choices between visits
(open `/dashboard` in the Next.js app). Passwords are hashed with Argon2id; the login session is an HttpOnly cookie held by the Next.js server;
memory about recipients is off until you turn it on. Details, limits and what is not built yet: [docs/ACCOUNTS.md](docs/ACCOUNTS.md).
The account data lives in a separate local file (`giftbro_accounts.db`, git-ignored); `giftbro.db` is never written to. Gift history, the wishlist and saved bundles arrive with additive migration v4 (a backup is written first; rollback is explicit and manual, see ACCOUNTS.md section 9c). The gift calendar adds migration v5 the same way (section 9d). Consent wording is a draft awaiting human review (section 9e).
Withdrawing memory also removes its copies from saved items, and deleting a recipient removes everything linked to them after a confirmed preview (section 9g). Database backups are **encrypted and expire within 30 days**: set `GIFTBRO_BACKUP_KEY` (generate with `python -m accounts.backups key`) before upgrading an existing accounts database (section 9f).

## 🔐 Security notes

A full security audit with findings, fixes and open items is in [docs/SECURITY_AUDIT.md](docs/SECURITY_AUDIT.md).

- Secrets live only in environment variables (`.env`, `frontend/.env.local`); both are git-ignored.
- The API requires an `X-API-Key` header and denies requests when no key is configured; it is rate limited, validates input, hides internal errors and sets security headers. CORS is off unless `GIFTBRO_CORS_ORIGINS` is set.
- The Streamlit app can optionally require a password (Argon2id hash in `GIFTBRO_APP_PASSWORD_HASH`). There are **no user accounts** yet.
- The Next.js frontend calls the API through a server-side proxy so the API key is never sent to the browser.
- **Discovery rate limits and the AI budget** (per anonymous session, per IP, new conversations, new sessions, per-session and global
  AI attempts) are configured by environment variables; see [docs/RATE_LIMITING.md](docs/RATE_LIMITING.md). They are beta defaults held
  **in memory for a single backend instance**: they are not shared across instances and reset when the process restarts, so the
  in-memory AI budget is **not** a durable spending safeguard. An anonymous, signed, HttpOnly session cookie is used only for rate
  limiting (7 days). Set `GIFTBRO_SESSION_SECRET` (the same value in `.env` and `frontend/.env.local`; required in production).
- **Conversation privacy.** A discovery conversation lives only in the API's memory and ends after two hours without a message. It can be read or continued only from the anonymous session that created it, and a different, forged or missing session gets the same "not found" as an unknown id. The browser stores nothing but the conversation's opaque id, in `sessionStorage` (never messages, recipients, budgets or results). Resuming a page is read-only and does not extend the two hours. Nothing a person types is written to the logs.
- **Recipient profile privacy.** Saved recipient details are used in a conversation only after a signed-in person chooses a recipient and reviews a preview. The API verifies the account itself from the HttpOnly login token (a client-supplied account id is never read), checks ownership of the recipient and the CSRF token, and re-checks the memory consent on every read. A conversation built from a profile is reachable only by that account from that browser session; signing out, withdrawing the memory consent, switching a recipient's memory off, or deleting the recipient or the account forgets it. Profile data lives only in server memory for the existing two hours (never in browser storage or the logs) and is never sent to an AI model.
- **Production requirement: `GIFTBRO_SESSION_SECRET`.** With `GIFTBRO_ENV=production` set in both `.env` and `frontend/.env.local`,
  the secret must be at least 32 random characters, identical on the API and the frontend, and never the public development value.
  The API refuses to start otherwise, and the frontend refuses to issue sessions. The public development fallback is only ever
  accepted outside production, where it is for local use only and logs a warning. The same secret also signs account CSRF tokens.

## 🧪 Tests

```bash
python -m unittest discover -s tests -v
```

Frontend end-to-end tests (Playwright; they start their own isolated API and Next.js stacks with AI off and mock data):

```bash
cd frontend
npm install
npm run test:e2e:install     # once: downloads the Chromium browser Playwright drives
npm run build                # the tests run the production build
npm run test:e2e             # set E2E_PYTHON to use a different Python interpreter
```

On Windows, keep the computer from idling into sleep during the run (from the project folder): `powershell -File scripts\run-e2e-awake.ps1`.
Rate-limit tests control time instead of waiting for it ([docs/RATE_LIMITING.md](docs/RATE_LIMITING.md) section 12a).

---

# 🗺️ GiftBro 2.0 planning

Design and planning documents are in `docs/` and `DESIGN.md` (the single source of truth for the visual system): product spec, architecture, database design, API design, roadmap, Stitch design audit, Stitch briefs, removal register and frontend phase reports. Some of these describe work that is still planned (accounts, recipient profiles, wishlist sync, occasion calendar, bundler). The live discovery engine and the redesigned `/`, `/discover` and gift reveal are implemented; see the status table above. Design exports from Google Stitch are kept locally in `design-reference/` for development reference.


---

# 🛒 Live discovery configuration

Retailer integrations are optional and disabled until configured (see `.env.example`). Myntra and Nykaa have no public API and are not integrated. Review each retailer's terms before enabling it; Flipkart's Terms of Use may conflict with multi-retailer comparison. Development-only mock retailers can be enabled with `GIFTBRO_DEV_MOCK_PROVIDER=1` (refused in production); their data is labelled MOCK and carries no links.
