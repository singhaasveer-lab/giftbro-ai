# GiftBro 2.0 — Conversational Live Product Discovery

Status: implemented as the primary recommendation architecture. **No retailer integration has been tested against a live service** (no credentials exist). This document states exactly what is built, what is verified, and what is not.

This supersedes the earlier "catalogue plus AI-generated ideas" direction and the catalogue-centred parts of the earlier planning documents. `gifts.csv` and the legacy engine are kept only as a backup and so the Streamlit app keeps working; the new flow does not read them (enforced by a test).

## 1. Architecture

```
user message
   ↓ requirements.py     extract (deterministic; Gemini optional) → merge into the running Requirement
   ↓ requirements.py     ready? else ask the single most useful missing question (chips, skippable, never repeated)
   ↓ search_planner.py   Requirement → shopper queries (Gemini optional; validated; deterministic fallback)
   ↓ product_discovery   fan out to configured retailer providers concurrently; per-provider isolation, status, cache
   ↓ normalizer.py       RawListing → comparable form (spec, brand, identifiers); drop unusable items
   ↓ filters.py          HARD constraints: budget, exclusions (+synonyms), out of stock, retailer preference
   ↓ matcher.py          duplicate removal; EXACT product grouping; labelled SIMILAR alternatives
   ↓ pricing.py          offers, freshness, comparison (exact + fresh + in stock + priced only)
   ↓ ranker.py           suitability score + diversity selection → 5 to 8 recommendations, with grounded reasons
   ↓ service.py          reply, brief, provider statuses, notices, search links when nothing real is available
```

Gemini is the "brain" for understanding free text and proposing queries. It is never a source of products, prices, links, ratings or availability, and the system works without it.

### Modules (adapted to the existing flat backend; no duplicate modules)

| Requested | Implemented | Notes |
|---|---|---|
| conversation_service | `discovery/service.py`, `discovery/conversation.py` | in-memory, TTL, bound to the creating anonymous session, resumable (section 5b) |
| requirement_extractor | `discovery/requirements.py`, `discovery/llm.py` | |
| search_planner | `discovery/search_planner.py` | |
| product_discovery_service | `discovery/product_discovery.py`, `discovery/cache.py` | |
| product_normalizer | `discovery/normalizer.py` | |
| product_matcher | `discovery/matcher.py` | |
| price_comparison_service | `discovery/pricing.py` | |
| recommendation_ranker | `discovery/ranker.py`, `discovery/filters.py` | hard constraints separate from scoring |
| integrations/retailers | `discovery/providers/{base,amazon,flipkart,dev_mock}.py` | each independent; no retailer logic in prompts |
| gift ideas (added later) | `discovery/ideas.py` | generated, clearly labelled suggestions; see section 5a |
| schemas | `discovery/schemas.py` | pydantic contracts |
| API | `discovery/api_routes.py`, mounted in `api.py` | |

### API (all require `X-API-Key`; rate limited; validated; unknown id = 404)
`GET /discover/providers`, `POST /discover/conversations`, `POST /discover/conversations/{id}/messages`, `POST …/actions` (skip, search, alternatives, reset, compare, set_budget, dismiss_idea), `PATCH …/requirement`, `GET` and `DELETE …/{id}`. The Next.js app calls them through a server-side proxy (`/api/discover`) so the key never reaches the browser.

## 2. Retailer API feasibility (researched 2026-11-15)

| Provider | Public API? | What the documentation says | Status in code |
|---|---|---|---|
| **Amazon India** | Yes: Creators API (replaces PA-API, which Amazon said would be deprecated on 15 May 2026) | Requires an Amazon Associates account for the marketplace and, per the docs read, at least 10 qualifying sales in the last 30 days; OAuth 2.0 client credentials; new credentials (PA-API keys do not carry over); India uses marketplace `www.amazon.in`; access can pause if sales fall below the threshold | Adapter written from the docs; **never run against the live API**; the SearchItems path is **inferred** (not stated on the pages read); caching, price-retention and display terms for India were **not read** |
| **Flipkart** | Yes: Affiliate API | Registered affiliate account; token from the affiliate dashboard; keyword search `GET …/affiliate/1.0/search.json` (max 10 results, no pagination); product feed 500 items per request; 20 calls per second; headers `Fk-Affiliate-Id`, `Fk-Affiliate-Token`; shipping charges and seller returned | Adapter written from the docs; **never run live**. **Terms risk:** the Terms of Use say use is "solely in conjunction with Flipkart's platform" and prohibit sub-licensing and use "in a similar or competitive platform". A multi-retailer comparison product may conflict. Get written clarification before launch. Price-caching/display rules: not stated |
| **Myntra** | **No public API found** | Official API is for sellers/partners; affiliate feeds go through third-party affiliate networks | **Not integrated.** Scrapers/data vendors exist but their legality depends on site terms, so they are excluded |
| **Nykaa** | **No public API found** | Nothing official found | **Not integrated** (same reasoning) |
| Licensed shopping-search (DataForSEO, SerpApi) | Paid APIs over Google Shopping results | Third-party pages list per-request/monthly pricing; they rely on scraping search engines, so Google's terms and India data-use rights are unclear | **Not integrated**; would need a legal review first |

Adding any provider = one new class implementing `RetailerProvider` (search, optional product detail), registered in `discovery/providers/__init__.py`.

## 3. Credentials required (environment variables only; none are set)

| Variable | Provider |
|---|---|
| `AMAZON_CREATORS_CLIENT_ID`, `AMAZON_CREATORS_CLIENT_SECRET`, `AMAZON_PARTNER_TAG`, optional `AMAZON_CREATORS_CREDENTIAL_VERSION` (default 3.2), `AMAZON_CREATORS_SEARCH_PATH` | Amazon Creators API |
| `FLIPKART_AFFILIATE_ID`, `FLIPKART_AFFILIATE_TOKEN` | Flipkart Affiliate API |
| `GEMINI_API_KEY` (existing) | Gemini (optional) |

Other settings: `GIFTBRO_PRICE_FRESH_SECONDS` (default 900), `GIFTBRO_CONVERSATION_TTL` (7200), `GIFTBRO_LLM_DEADLINE_SECONDS` (14; the Gemini API rejects request deadlines under 10 s), `GIFTBRO_LLM=0` to disable Gemini, `GIFTBRO_DEV_MOCK_PROVIDER=1` (development only, refused in production).

## 4. Costs (only what was found; verify before committing)

- Amazon Creators API and Flipkart Affiliate API: no usage fee was stated in the pages read. Amazon's access depends on generating qualifying affiliate sales.
- DataForSEO and SerpApi (not integrated): secondary sources quote roughly $0.001 per Google Shopping request and around $75 per month for 5,000 searches. **Unverified.**
- Gemini: pricing was not checked. Calls are bounded by a 9-second deadline, at most two attempts, a per-conversation hourly cap, and Gemini is only used for free-text extraction and query planning.

## 5. Honesty and transparency guarantees (tested)

- Every offer carries: retailer, price (integer paise), URL (provider-supplied, HTTPS, allow-listed retailer domain only), availability (or "Not provided"), seller, variant, `last_checked`, and a stale flag. Missing data stays missing.
- Listed price, offer-dependent price, shipping and estimated total are separate fields. Offer-dependent prices never drive "lowest"; estimated total exists only when shipping is known.
- A price comparison exists only between **exact** matches (same GTIN, or same brand + model/identical model tokens + identical variant). Different colour/storage/size/pack, or different brand, is never exact. Similar items are labelled "Similar item" and excluded from savings claims. One retailer = "no comparison possible".
- Provider failures are reported per retailer and never block others. With no integration configured, the UI says so plainly and offers **search links** clearly labelled as search pages.
- The UI displays that final prices and stock are confirmed on the retailer's site, and that adapters are "not verified live".
- The provider cache stores retailer data only (never user text), expires per provider, and preserves the original fetch time so "last checked" is accurate. Conversations are in memory, expire after two hours, and are reachable only with their unguessable id AND from the anonymous session that created them (section 5b).

## 5a. Gift ideas: generated suggestions, kept apart from products (added 2026-11-22)

**Why.** Real products can only come from a retailer provider, and none is connected. Before this, a user who finished the conversation got a plain "not connected" message and one generic set of search links. Ideas give a useful answer now, and stay useful later (when a search finds nothing, or to explore beyond the products returned) without ever being passed off as products.

**What an idea is.** A suggestion of something worth looking for (for example "Watercolor paint set"), chosen because of something the user said, with links to each retailer's own **search page**. Type `Idea` (`discovery/schemas.py`): `id`, `title`, `reasons`, `search_links`, `kind = "idea"`. It has **no price, stock, rating, brand, image or product link**. It is returned in `TurnResult.ideas`, never in `recommendations`, so the two cannot be confused.

**How they are chosen** (`discovery/ideas.py`, deterministic, no network, no model call, no randomness):
- Candidates come from a built-in lexicon: interests (the search planner's 29 expansions plus 45 more, 74 in all), requested styles and personality, the occasion and the relationship. Each match adds weight (interest 3, style 2, personality 1.5, occasion 1, relationship 1); the best six are chosen with at most two per source first, so the list is varied.
- Every reason names something the user said or chose ("Matches her interest in painting", "Fits the romantic style you asked for", "Suits the occasion: birthday"). With a brief too short to say anything, a few general ideas are shown with that exact reason.
- **Hard constraints always apply:** excluded categories (with the same synonyms the product filter uses), excluded brands and ruled-out products never appear. A property test checks every interest, style, occasion and relationship in the lexicon against eleven exclusions.
- **Budget sense (coarse, never displayed):** a short list of ideas that usually cost more (projector, gaming headset, wireless earbuds and similar) is hidden when the stated maximum budget is under ₹1,500 or the user asked for "affordable", and boosted for "premium". This is a heuristic, not price data, and no price is ever shown for an idea.
- **User text never reaches an idea.** It is used only to match the lexicon; titles come from the lexicon and links are the percent-encoded title, so hostile input cannot inject anything (tested).

**Conversation behaviour.** Every search turn returns ideas. "Show me alternatives" skips ideas already shown. "Not for me" (`dismiss_idea`) drops one idea for the rest of the conversation and offers the next best in its place, without searching a retailer or calling a model, and keeps the products, providers and brief of the last search exactly as they were. Starting over forgets dismissals. Refining the brief ("nothing in jewellery", "more romantic", a lower budget) reshapes the ideas.

**Links.** Search pages on Amazon India, Flipkart and Google Shopping only (the existing `search_links`), https, labelled "Search on ...", opened with `rel="noopener noreferrer nofollow sponsored"`. If the user limited the search to certain retailers, ONLY those retailers' links are shown. If none of the retailers they chose has a search page we can build (for example Myntra), the idea carries no links at all and the card says so ("You limited the search to myntra, and there is no search link we can offer for it. Search there for ... yourself."); it never points the user at stores they did not choose. (Until 2026-11-22 this case fell back to all three links; that was fixed and is covered by tests.)

**Frontend.** `frontend/components/discover/IdeaList.tsx`, shown in `/discover` after any real products: heading "Gift ideas" (or "More ideas to explore" when products are above), the tag "Ideas, not product listings", a note that no price, stock or retailer data is attached, and cards with an IDEA tag, the title, reasons, "Search for this on" links and a "Not for me" button. No price, image, rank badge, stock or Visit button appears anywhere in an idea. Focus moves to the section heading after a dismissal. The API proxy allow-lists the new action and validates the idea id (12 hex characters).

**Limits.** The lexicon is finite (74 interests, 16 styles, 22 occasions, 25 relationships): an interest it does not know contributes no ideas (the style, occasion and relationship ideas still appear). Ideas are search directions, not verified listings, and say nothing about availability or price. They are not personalised by an AI model; model-written ideas are a possible later step that would need the existing AI budget. Ideas are not saved to wishlists.

## 5b. Resumable conversations (added 2026-11-22)

**What the user gets.** Refreshing the page, or navigating away and coming back in the same browser tab, brings the active conversation back: the chat, the search brief, the latest products and ideas, any question in progress, and the ideas already dismissed. Refining carries on in the same conversation, with the earlier context still in force. The gift reveal is not replayed.

**How it works.**
1. **Server (unchanged storage).** A conversation is still held only in the API process's memory (`discovery/conversation.py`). Nothing is written to a database or to disk. The conversation now also remembers its owner (the anonymous session that created it) and its last turn (`last_turn`: whatever the last request returned, whether a question, a search, a comparison or a dismissal).
2. **`GET /discover/conversations/{id}`** returns exactly what the page needs to draw itself again: `messages` (role and text only), `requirement`, `recommendations`, and `turn`, the last turn as it was last sent. It returns nothing internal: no prompts, model output, keys, credentials, provider internals or session identifiers (a test checks the exact set of fields and scans the payload for secrets).
3. **Browser.** The page keeps ONE thing in `sessionStorage`: the opaque conversation id (key `giftbro.conversation`, `frontend/lib/conversation-id.ts`). On load it reads the id, and if it is well formed it asks the Next.js proxy for a `resume` (`POST /api/discover {op: "resume", conversation_id}`, which the proxy turns into the GET above). Anything that is not a conversation id is discarded and never sent.
4. **Restore.** The page draws the messages (without the typing animation) and the last turn. Typing and every button are disabled while it restores, so a message cannot start a second conversation.

**What is stored in the browser.** Only the opaque id, in `sessionStorage` (one tab, cleared when the tab closes). No message, recipient, interest, budget, product, idea or any other personal detail is written to `localStorage`, `sessionStorage`, IndexedDB or a readable cookie (an end-to-end test checks this). The existing wishlist ("Save") still uses `localStorage`, only when a person saves a gift, as before.

**Ownership.** A conversation is accessible only from the anonymous session that created it (the signed `gb_sid` cookie, whose id the proxy forwards as a header the browser cannot send). Reading, continuing, changing or deleting it from any other session, from an unsigned or forged session, or with an unknown, expired or malformed id all fail the same way (404, or 422 for a malformed id), so an id cannot be probed. A refused lookup never refreshes the conversation's expiry. This binds a conversation to a browser's anonymous session, not to a person: it is not an account feature.

**The two-hour expiry is unchanged** (`GIFTBRO_CONVERSATION_TTL`, default 7200 s). The clock runs from the last message or action. Resuming is read-only and does NOT reset it, so refreshing a page can never keep a conversation alive. The id format is `^[A-Za-z0-9_-]{20,64}$`, checked by the proxy and by every conversation route.

**Outcomes.**
| Situation | What happens |
|---|---|
| Normal refresh or return | Conversation restored; the same id continues |
| Expired, unknown, restarted server, or a different anonymous session | The stored id is cleared; the page says the earlier conversation has ended and starts one fresh conversation |
| Network or server error while restoring | Nothing is lost or started; the id is kept; a message offers "Try again" or "Start a new conversation" |
| Rate limited while restoring | Same as above, with the rate-limit wording |
| A homepage search (`/discover?q=...`) | Always a new conversation; the query is removed from the address once it exists, so a later refresh resumes it |
| Stored value that is not an id | Ignored, removed, never sent |
| A conversation never spoken to | Resumed, and asks the first question in the same conversation |

**Limits (by design).** Conversation data stays in server memory: a backend restart, a second server process, or the two-hour expiry ends a conversation, and the page then starts fresh. A conversation is not saved across devices or browsers, and a new tab does not inherit another tab's conversation (sessionStorage is per tab). Cookies expire after seven days but conversations after two hours. Several backend workers would not share conversations (the existing single-instance limit). Saving conversations to an account, so they follow a person, is later work.

## 5c. Recipient intelligence: saved recipient profiles in the conversation (added 2026-11-22)

**What the user gets.** A signed-in person who has saved recipients sees "Gifting for someone you've saved?" above the chat. They choose a recipient (say Mum), **review exactly what will be used**, and only then click "Use this profile". The brief is pre-filled from the profile; the occasion and budget are asked for fresh; everything stays editable; "Remove profile" and "Choose someone else" are always there. Visitors who are not signed in see no change at all.

**What a profile can contribute is fixed by what the account system already stores. Nothing is invented.**

| Saved in the account | Used for | Notes |
|---|---|---|
| name | the label ("Mum's saved profile") | the person's own words |
| relationship | the brief's relationship | normalised ("Mum" is not inferred from the name) |
| trait scores (0 to 1) at or above 0.6 | gift style for ranking, search planning and ideas; personality for ideas | each trait keeps who recorded it: **user**, quiz or memory |
| memory "likes" (consent needed) | interests | split on commas and "and"; a long sentence is listed as "not used" |
| memory "dislikes" and "allergy" (consent needed) | exclusions | see below |
| memory "owns" (consent needed) | products not to suggest again | |
| memory "style" (consent needed) | a gift style, only if it matches one GiftBro understands | otherwise listed as "not used" |
| memory "note" | **never used** | unrelated personal text |
| e-mail, birthday, age band, account preferences (default budget etc.) | **never used** | not needed; a budget is confirmed for each gift |

**Consent boundaries.** Saved memory is read only when BOTH the account-level `memory` consent and the recipient's own switch are on, and this is checked inside `Accounts.discovery_profile` on **every** read (never assumed from an earlier answer, and independent of any cleanup). When memory is off the preview says so plainly ("Memory is on for your account but switched off for Mum, so Mum's saved likes and dislikes are not used") with a link to the dashboard; only the relationship and traits are used. Nothing here adds or changes a consent mechanism.

**Saved dislikes become exclusions, for products and for ideas.** A dislike is stored as a **canonical category** when its words clearly belong to one, so the existing filters (with their synonyms) catch every related item: "Strong fragrances" becomes **scents**, which also removes perfume, scented candles, incense, aromatherapy and attar. Otherwise the saved words themselves are the exclusion. Exclusions are applied by the same hard-constraint filter as every other exclusion (`discovery/filters.py`), so they cannot be overridden by ranking, and by the idea generator (`discovery/ideas.py`). The preview shows both the saved words and what they became ("Strong fragrances → scents"). Allergies are treated the same way and labelled as allergies.

**Honest explanations.** Reasons name where something came from: "Matches Mum's saved interest in gardening", "Fits Mum's saved practical preference". A trait recorded by a quiz is worded "from Mum's quiz", one inferred from memory "inferred from Mum's saved notes"; neither is ever called "saved". Something the person typed themselves is never called saved.

**Editable, and honest about edits.** The profile's contribution is merged into the brief and recorded exactly (only values that were not already there). The brief panel names what came from the profile ("Saved for Mum: gardening, reading"; "Saved dislike for Mum: scents"). If the person removes one of those chips, the profile card says "You have removed from this brief: exclusion: scents" and never claims it is still in force. **Removing the profile** takes out only what it added; anything the person typed or edited in themselves stays. **Switching recipients** first removes the previous recipient's contribution, so one recipient's preferences never linger under another. Start over forgets the profile.

**Occasion and budget are never inherited.** After a profile is applied the conversation asks "What's the occasion?" and for a budget as usual (or keeps what was already said in this conversation). If a search was already running, applying or removing a profile searches again with the new brief.

### Data flow

```
browser (React state only)        Next.js /api/discover                  Python API                                 account database
------------------------          ------------------------------        --------------------------------------    ----------------
list of saved recipients   <----  /api/account/recipients (existing) ---- names and relationships only
click "Mum"  --------------->     profile_preview {recipient_id}  ----->  verify login token  ->  discovery_profile ->  recipient, traits, consented memory
review card  <---------------     {profile summary}              <-----  (404 if not THIS account's)
"Use this profile" ---------->    profile_apply {conversation, rid} --->  verify login + CSRF token, own the conversation,
                                  (same-origin check, login cookie         re-read the profile, bind the conversation   audit: "recipient_used_in_discovery"
                                   forwarded as X-GiftBro-Auth)            to the account, merge into the brief
brief + results  <------------    TurnResult (incl. profile summary) <---  conversation in server memory (2 hours)
sessionStorage: ONLY the opaque conversation id (as for every conversation)
```

### Account-to-conversation security

* **The account is never taken from the client.** The Next.js server forwards the HttpOnly login cookie in `X-GiftBro-Auth` (a header a browser cannot set); the API verifies it against the account database for every discovery request (`Viewer` dependency in `discovery/api_routes.py`). A user id in a body, query or header is not read; a body with unknown fields (such as `user_id`) is refused with 422, and a test shows that the same request with someone else's id still acts as the verified account.
* **Choosing a profile needs a signed-in account, the CSRF token and the same site.** The proxy refuses a cross-site call (403), a missing login (401) and malformed ids (422/400); the API refuses a missing or wrong CSRF token (403) and someone else's recipient (404, identical to a missing one). Previewing is read-only and records nothing.
* **A profile conversation belongs to the account AND the browser session.** The anonymous-session ownership of section 5b is unchanged. In addition, once a profile is applied, `ConversationState.account_id` records the verified account. From then on every read, message, action, edit and delete needs the owning browser session **and** a valid login of that same account. Signed out, another account, or the right account in another browser all get the same 404 as an unknown id, and a refused lookup never refreshes the expiry. Anonymous conversations are untouched: a login alone never binds a conversation or reads a recipient.
* **Sign-out and revocation.** Signing out erases this browser's profile conversations outright (shared computers); the same account's conversations on another device are not disturbed. A login session revoked another way (password change, expiry) locks the conversation, which then expires within two hours. If a second account signs in on the same browser without the first signing out, the first account's conversation is unreachable to it.
* **Erasure hooks** (`accounts/hooks.py`): withdrawing the memory consent or switching a recipient's memory off forgets conversations that **used memory**; deleting a recipient forgets that recipient's conversations; deleting the account forgets all of the account's. Renaming a recipient or editing traits does not.
* **Nothing profile-related is exposed anonymously.** A profile summary exists only in responses to the owning account on the owning session; public and anonymous endpoints, and other sessions' responses, never carry it (tested by scanning them for the label, interests, e-mail and ids).
* **No AI model ever sees a saved profile.** The optional Gemini helpers (understanding a message the built-in parser cannot read, planning search queries) are sent the current brief as context, and with a profile the brief holds the person's saved (and possibly consented-memory) details. So **a conversation that uses a saved profile never calls an AI model**: understanding and query planning stay deterministic (`DiscoveryService._should_use_llm`, `_queries`). A test records everything a model would have been sent: nothing while the profile is in use, and, once the profile is removed, nothing it added. The cost is that such a conversation gets no AI help with unusual phrasing; redacting the brief before it is sent is possible later work.
* **Server memory only, same lifetime.** Profile-derived data lives in the conversation in the API process's memory for the existing two hours. No database or file is written, no new table or migration exists, and the lifetime is unchanged. The browser still stores only the opaque conversation id in `sessionStorage`; the saved-recipient list and the preview exist only in React state. No profile data or message text is logged (tested with distinctive markers); the one log line is a count ("forgot 1 profile-based conversation(s)").

### Where it lives

Backend: `discovery/profile.py` (mapping, provenance, apply/remove), `accounts/service.py` (`discovery_profile`), `accounts/hooks.py` (erasure), `discovery/api_routes.py` (`/discover/profile/preview`, `POST` and `DELETE /discover/conversations/{id}/profile`, the `Viewer` dependency), `discovery/conversation.py` (account binding, `erase_for`), `discovery/service.py`, `ranker.py` and `ideas.py` (profile-aware reasons). Frontend: `components/discover/ProfilePanel.tsx`, `RequirementPanel.tsx`, `app/discover/ChatDiscover.tsx`, `app/api/discover/route.ts` (the three profile operations; the login cookie forwarded on every discovery call).

### Limits

* Account-level **preferences** (default budget, excluded categories and brands, preferred retailers) are not used; they are the person's, not the recipient's.
* Recipients must be created and their memory managed in the dashboard; this flow does not create or edit them.
* A trait with no matching gift style ("adventurous", "technology") influences ideas only at most, not ranking.
* The trait threshold (0.6) and the canonical exclusion groups (scents, jewellery, clothing, candles, chocolate, flowers, plants, books, toys, alcohol, electronics, mugs) are heuristics; a dislike outside them is matched by its own words, which catches only titles containing those words.
* A profile conversation does not survive sign-out, a server restart or two hours, and does not follow the person to another device. Unrelated edits to a recipient made in the dashboard after a profile was applied are not reflected until it is chosen again.
* The dashboard's "memory" consent wording is still a draft (see `docs/ACCOUNTS.md`). Memory text is free text typed by the person: it is trusted as theirs, but only as matching terms, never as instructions, and it is never sent to an AI model (see above).
* A conversation using a saved profile gets no AI-assisted understanding or query planning (a deliberate privacy trade-off).
* Not screen-reader tested (see `docs/NVDA_MANUAL_TEST_CHECKLIST.md`). Focus moves to the review and then to the "using" summary.

## 5d. Gift memory: preferences learned from a conversation (added 2026-11-23)

When a conversation uses a saved recipient (5c) and memory is on for both the account and that recipient, GiftBro can propose **reusable preferences** the person stated about them ("She loves gardening", "She prefers handmade gifts", "She doesn't like strong fragrances"). Nothing is saved unless the person approves that item.

* **Deterministic and local.** `discovery/memory.py` reads the chat with patterns; it imports no model or network code (a test enforces this) and the text never leaves the server. Only kinds that are reusable are learnable: **likes, dislikes, style, owns**. Allergies and free notes are never learned; health words are never proposed or saved (`accounts/textnorm.is_sensitive`).
* **Not remembered:** temporary budgets, one-time instructions, occasions, guesses and hedged statements ("maybe", "I think"), first-person statements, questions. An unclear statement is handed back to the person to word themselves.
* **Review.** After each turn the page shows "Anything worth remembering for Mum?": each card quotes what was said, can be approved as proposed, edited then approved, or dismissed; "Not now" dismisses all. The person can also add one by hand. Already-saved and temporary items are listed separately and truthfully.
* **Backend rules.** `Accounts.add_memory(..., learned=True)` re-checks the learnable kind, sensitivity, the limit, **both consents**, duplicates (409 `duplicate`) and conflicts (a like against a saved dislike is 409 `conflict`), and audits `recipient_memory_learned` (an action, never the text). The recipient is never client-supplied: it is the one chosen for the conversation. The account is the verified login; another account or another browser session gets the same 404 as a missing conversation.
* **Effect.** Saved memory shapes later discovery: likes become interests, dislikes become exclusions, owns are not suggested again, style memories adjust ranking. **The current conversation always wins**: "not handmade this time" sets the saved style aside for this conversation and the profile card says so (`ProfileSummary.overridden`). The profile card distinguishes what the person saved, what a quiz recorded, and what the conversation supplied.
* **Management.** Saved memories are edited or forgotten in the Dashboard (Recipients, with a read-only "Gift memory" overview); consent withdrawal and "memory off" still erase, and still forget conversations that used memory.
* **API:** `GET /discover/conversations/{id}/memory`, `POST .../memory`, `POST .../memory/dismiss` (account + CSRF).

## 5e. Gift history and repeat-gift awareness (added 2026-11-23)

The person's own record of gifts per recipient: **name, recipient, occasion, date, category, notes, status (Considering, Planned, Purchased, Given), an optional picture link (https), an optional amount they typed, and an optional link to a wishlist item.** Dashboard, "Gift history": a timeline grouped by month, filters (recipient, occasion, status), search, "Recently given", edit and remove.

* **Never assumed.** A gift is Considering unless the person sets otherwise. "Purchased"/"Given" happen only through an explicit action (the status control, "I bought it", "I gave it", or moving a wishlist item to history). Saving to the wishlist or mentioning a gift in chat records nothing.
* **Amounts.** `amount_minor` is what the person entered and is labelled "Entered by you". It is never a verified price.
* **Kept apart from preferences.** History is not memory and never changes a preference. It is never sent to an AI model.
* **Repeat awareness** (`discovery/history.py`): for a conversation bound to an account **and** a recipient, each idea is compared (meaningful-word overlap, simple stemming, generic words ignored) with that recipient's **planned, purchased and given** gifts (never merely "considering"). A match adds a note that says which gift, its status and date, and *why* it looks similar, for example "You recorded giving Mum "Herb garden kit" (Jan 2026). This idea looks similar (it shares: garden, herb). You can still choose it." **It only annotates: an idea is never removed** (the bundler orders flagged gifts after fresh ones but never drops them). "That's fine" hides the note for the conversation (`POST /discover/conversations/{id}/repeat-ack`). Notes are recomputed from the database on every turn and every resume, so they never outlive the history that produced them. Anonymous conversations never read history.

## 5f. Wishlist (added 2026-11-23)

One list with four **clearly labelled kinds**: **Gift idea** (saved from a chat, keeping its original reasons and a source label such as "Suggested for birthday · mother"), **Your own entry**, **Gift Studio concept**, **Gift bundle**. None is a verified product: no price, link, stock or retailer exists for any of them, in the schema, the API or the UI, and the API refuses a payload with such a key.

* Add, edit, remove; priority (high/medium/low, changeable on the card); recipient, occasion, category, notes; **duplicate prevention** (same kind and same normalised title for the same recipient is 409; a different recipient or kind is fine); search; sort (newest, oldest, title, priority); filters (type, recipient, occasion, category, priority, still-to-buy or bought); group by recipient, occasion, category, priority or type.
* **Move to gift history** is an explicit dialog (status, recipient, date, optional amount, notes); choosing Purchased or Given marks the item bought and it leaves "Still to buy"; Planned leaves it.
* **Saving from discovery:** `POST /discover/conversations/{id}/wishlist {idea_id, priority?, note?}` takes the idea's title and reasons from the **server's own copy** of the conversation (a client cannot save text GiftBro did not suggest). "Back to discovery" returns to the same resumable conversation (the opaque id in `sessionStorage`, two-hour lifetime unchanged).

## 5g. Gift Bundler (added 2026-11-23)

`/bundler`, `discovery/bundler.py`, `POST /discover/bundler/build|replace`, `POST /discover/conversations/{id}/bundle`. Deterministic; no model; no retailer data. Inputs: recipient (optional, signed in), budget, number of gifts (1 to 6), occasion, interests, style, things to leave out.

* **Complementary, varied:** one gift per category or source before any category repeats (never three of a kind).
* **With a saved recipient** (ownership and consents enforced by the account service): approved likes and styles, **saved exclusions and "already owns"**, the **gift history** (similar gifts flagged and ordered after fresh ideas), and **suitable wishlist ideas** for that recipient (high priority first; purchased items and nested bundles are never used).
* **Budget intelligence uses suggested allocations, not prices.** The budget is split into whole-rupee shares (the main gift larger) that **sum to exactly the budget, never more** (tested across many budgets). Three amounts are kept apart and labelled: **Suggested** (GiftBro's share), **Price you found** (typed by the person) and **Amount you paid** (typed by the person). The counted total uses the most specific amount that exists for each gift; **"Within budget" appears only when the counted total is within the budget**, otherwise "Over your budget by ₹X". Totals are recomputed on the server on every save and read (`accounts/gifting.bundle_totals`); the browser's totals are display only, and a client-supplied total is refused.
* **Edit** names and prices, **replace one gift** (keeps that place's suggested amount, avoids anything already in the bundle, prefers a category not yet present), remove a gift, try a different bundle, **save** (signed in), **add to wishlist** as a bundle idea; in the Dashboard "Bundles": open, edit, **duplicate and modify** (the original is untouched), delete.
* A very small budget reduces the number of gifts and says so; under ₹50 is refused. Anonymous visitors can build bundles from what they type; saving needs an account.

## 5h. Gift Studio (added 2026-11-23)

`/studio`, `discovery/studio.py`, `POST /discover/studio/concept|message`. **Deterministic templates: no AI model, no network.** Everything said about the recipient comes from what the person typed or, for a signed-in person who picks a saved recipient, that recipient's approved profile (read on the server; both memory consents enforced). Nothing is invented: a memory concept with no memory supplied says so and asks for one.

* **Concepts** across nine themes (curated gift box, DIY combination, handmade, memory-based, experience, surprise, card and note, wrapping and presentation, themed plan). Each has a description, **why it suits (only user-provided facts)**, materials, difficulty and time, a **suggested budget allocation** that sums to the budget (suggestions, not prices), personalisation options, step-by-step preparation and presentation ideas, and is labelled "A concept, not a product".
* **Interactive:** try a different concept, change theme, change budget, add personal details, edit or remove components, **save to the wishlist** (as a Gift Studio concept), **turn into a bundle** (the components become bundle lines, saved to the account).
* **Messages** (birthday, gift card, letter, short note, photo caption; warm, playful, heartfelt or formal): an **editable draft** that uses only the names and details typed; with no detail it leaves a visible `[bracketed]` gap rather than a made-up memory. Copy, edit, or ask for another draft.
* With a saved recipient the concept is also checked against the gift history for a repeat note.

## 5i. How the six parts connect, and navigation (added 2026-11-23)

UNDERSTAND (saved recipients, quiz traits, approved memory) feeds REMEMBER (explicitly approved preferences), which shapes DISCOVER (ideas and ranking; the current request always wins; history informs but never forbids). ORGANISE keeps what the person decides to keep: the wishlist (ideas, own entries, concepts, bundles) and the gift history. CREATE (Studio) and PLAN (Bundler) read the same approved profile, exclusions, history and wishlist, and write back to the wishlist and bundles.

* **Navigation:** primary bar: Home, Discover, Bundler, Studio, Dashboard. Dashboard tabs: Overview, Recipients, **Gift memory**, **Gift history**, **Wishlist**, **Bundles**, "Hearted in this browser" (the older browser-only list of hearted products), Preferences, Privacy, Account; deep links such as `/dashboard?tab=history&recipient=ID`. Recipient cards link to that person's gift history. Discover links to the Bundler and the Studio.
* **Anonymous visitors** keep anonymous discovery, the Bundler and the Studio (from what they type); every account feature asks them to sign in and says why.
* **Privacy:** nothing personal in `localStorage` or `sessionStorage` (only the opaque conversation id); no gift, recipient or memory text in logs (tested with markers); saved profile data is never sent to Gemini; a profile conversation never calls a model.

### Limits of this layer

* Studio and bundler content comes from built-in templates and the existing idea lexicon, so variety is finite; "try a different one" cycles through a limited set.
* Similarity is word overlap, not understanding: it can miss a synonym ("sneakers" and "trainers") or flag a loose match; it only ever adds a note.
* The wishlist and history are not shared between accounts, send no reminders, and hold no images other than a link the person pastes (shown from that https address).
* Retailer, affiliate and purchase features are out of scope and not implemented: nothing here can buy, price-check or verify a product.
* Not screen-reader tested (see `docs/NVDA_MANUAL_TEST_CHECKLIST.md`).

## 5j. Gift calendar and in-app reminders (added 2026-11-27)

Dashboard, "Calendar" (`accounts/occasions.py`, `CalendarSection.tsx`, `ReminderPanel.tsx`).

* **Occasions:** birthday, anniversary, festival, personal milestone or custom; name, optional recipient, date, every year or once, notes, reminder days, active or paused. Create, edit, delete.
* **Views:** Upcoming (next 7 days, days 8 to 30), Month (keyboard grid), Timeline (next 12 months), Past (the last year, plus older one-time occasions); filters by recipient and category; empty states.
* **Dates** are date-only; 29 February is marked on 28 February in non-leap years. A recurring occasion never occurs before its first date.
* **Saved birthdays** are offered ("Use this birthday") and never added silently.
* **Reminders:** 30, 14, 7, 3 and 1 days before, any number, none pre-selected. **In-app only**, on the Dashboard overview and the calendar, only with the reminders consent. Nothing is e-mailed or pushed and nothing runs while the person is away. At most **one reminder per occasion per date**, showing the current stage. *Dismiss* hides this stage (a closer chosen one still appears), *Snooze* (1, 3 or 7 days in the page; 1 to 30 in the API) never goes past the day itself, *Mark handled* covers that year and can be undone.
* **From an occasion:** previous gifts, saved preferences (only while memory is on) and wishlist ideas; links to Discover, the Bundler, the Studio, history, wishlist and "Record a gift". Bundler and Studio are filled in and wait for the person to press their button.

### Planning in discovery

`/discover?plan=<occasion id>` shows an offer; starting it opens a **new** conversation and calls `POST /discover/conversations/{id}/occasion {occasion_id, budget?, use_profile, today?}` (account + CSRF + ownership). It sets the occasion (and the budget and saved profile only if chosen) and **never searches**; the person answers, types or presses "Search for ideas now". With the saved profile, approved preferences, exclusions and gift-history repeat notes apply as in 5c and 5e; without it nothing saved about the recipient is read. Either way the conversation then belongs to that account and browser, **never calls an AI model**, is forgotten if the recipient or account is deleted or the person signs out, and keeps the two-hour lifetime. The address carries only the opaque occasion id; browser storage still holds only the conversation id.

### Limits

* Festivals have no built-in dates: the person enters them (moving festivals must be entered each year as one-time occasions).
* No e-mail, push or calendar-file integration; reminders are seen only when the site is open.
* Deleting an occasion does not end a conversation already planning it (it expires within two hours).

## 5k. Accessibility (added 2026-11-27)

Engineering goal WCAG 2.2 AA; **not certified, and not yet tested with a screen reader** (`docs/ACCESSIBILITY_MANUAL_CHECKLIST.md`). Changes: shared tab list with arrow keys (calendar, Studio; Studio text now survives switching tabs); keyboard month grid; two-step delete buttons that move and restore focus; focus kept on the section after removals; success messages in an always-present polite region; field errors tied to their fields (Bundler budget and price fields, calendar form); clearer names for Studio components and price fields; a cream focus ring on burgundy panels; a reduced-motion safety net; small targets and a 320 px overflow fixed. `frontend/e2e/accessibility.spec.ts` checks accessible names, ids and references, one heading and a main landmark, text contrast on flat colours, 24 px targets, no sideways scrolling at 640 and 320 px, focus rings, dialog focus trapping and restoration, tabs, announcements and reduced motion, and includes a test that the audit detects planted problems.

**Finalisation pass (2026-11-28).** Fixed: skipped heading levels (recipient forms, ungrouped wishlist); focus dropped after opening or leaving the recipient editor, forgetting a memory, changing a gift status, moving a wishlist item, opening, closing or removing from a bundle, replacing a bundle gift, starting or searching a plan, saving an idea, dismissing a repeat note or memory proposal; the page behind a dialog is now inert and focus returns to the heading if the opener has gone; selection and control edges in forced-colours mode; sideways scrolling with 200% root text (the top navigation wraps). `accessibility-states.spec.ts` covers editing states, recipient selection, memory proposals, focus retention, enlarged text and emulated forced colours. These are simulations, not assistive-technology testing.

## 5l. Privacy and data governance (added 2026-11-29)

Details: `docs/ACCOUNTS.md` sections 9e to 9g. In short, across the six parts: **Understand / Remember** nothing withdrawn is read or offered again; **Discover** chats that drew on the withdrawn memory (or the deleted recipient) end, even if the profile had been removed from them; **Organise** saved items stay but lose copied explanations, and recipient deletion removes the items linked to that person; **Create / Plan** generated concept text and bundle explanations that quoted the memory are removed, and new concepts and bundles cannot use it. Recipient deletion is previewed by type and confirmed explicitly. Database backups are encrypted and expire within 30 days.

## 6. Database

Conversations are deliberately in memory only. The legacy `giftbro.db` is untouched. Gift history, the wishlist and saved bundles live in the accounts database (migration v4) and the gift calendar (migration v5), each additive, with a backup and an explicit rollback: see `docs/ACCOUNTS.md` sections 9c and 9d; discovery itself writes nothing to any database.

## 7. Security

API-key auth, rate limits, strict request validation (`extra=forbid`, length caps, enums), generic errors, URL allow-listing for provider links and https-only images, user text passed to Gemini as quoted data with an instruction to ignore embedded commands, output validated against a schema, no secrets in logs or responses, credentials only in environment variables. Known limits: single-process in-memory stores (not suitable for multiple workers), the BFF shares one API key (accounts are a later phase), no CSP yet for third-party retailer images.

## 8. Frontend

`/discover` is now the conversational experience: animated chat (typing indicator, Motion-Primitives text shimmer, staggered chips), an editable search brief (removable chips, animated budget stepper), animated result cards (Tilt), an expandable price-comparison table with the lowest verified offer highlighted, side-by-side comparison of 2 to 4 products, save to wishlist (browser-local), find alternatives, refinement chips, retailer status list, an explicit "live retailer search isn't connected" state, and labelled gift ideas with a "Not for me" control (section 5a). The old catalogue flow remains reachable, unlinked, at `/discover/legacy` with a legacy banner.

## 9. Implementation phases

1. **Done:** architecture, conversation engine, providers (Amazon, Flipkart adapters unverified), matching, pricing, ranking, API, UI, and labelled gift ideas (section 5a).
2. **Next (needs you):** obtain credentials and approvals (Associates account, Flipkart affiliate token), resolve Flipkart's terms question, read Amazon India's operating agreement for price retention/display rules.
3. Then: run the adapters against the live APIs, confirm the SearchItems path and resource names, record real response samples as fixtures, set cache lifetimes to what the terms allow.
4. Done: resumable conversations (section 5b).
5. Done: recipient intelligence, saved recipient profiles in the conversation (section 5c).
6. Done: gift memory, gift history, the wishlist, the Gift Bundler and Gift Studio (sections 5d to 5i).
7. Done: gift calendar with in-app reminders, planning from an occasion, and accessibility checks (sections 5j and 5k).
8. Later: saving a conversation's brief back to the recipient (with consent), occasion reminders from saved birthdays, persistence for saved briefs and conversations (accounts, so they follow a person across devices), redacted AI assistance for profile conversations, streaming responses, additional providers, Gemini explanation rewriting.

## 10. Test report

Automated, all using mock data clearly labelled as fixtures; no test proves a live integration works. As of 2026-11-22: 444 Python tests (`python -m unittest discover -s tests`) and 108 Playwright end-to-end tests, all passing.
- **Gift ideas** (section 5a): 32 Python tests in `tests/test_ideas.py` (shape, grounding, search-only links, an exclusion property test across the whole lexicon, budget sense, dismissal, alternatives, refinement, the retailer filter, HTTP validation) and 6 in `frontend/e2e/ideas.spec.ts`. Five deliberate breakages (exclusions ignored, budget sense off, dismissals ignored, a non-https link, the variety cap removed) are each caught.
- **Resumable conversations** (section 5b): 23 Python tests in `tests/test_resume.py` (store ownership and expiry, the last turn recorded for every kind of turn, exact resume payload, refining after a resume, a question in progress, dismissals, an empty conversation, read-only resume, expiry, malformed and missing ids, another or forged session, no internal data in the payload, no user text in logs) and 13 in `frontend/e2e/resume.spec.ts` (refresh, navigating away by URL and by the site's links, nothing but the id in browser storage, an ended conversation, a tampered stored value, a network failure with Try again and with Start over, nothing sendable while restoring, a different visitor, id validation at the proxy, dismissals after a refresh, a homepage `?q=` search, Start over). Six deliberate breakages (owner check removed, resume refreshing the expiry, a refused lookup refreshing it, delete ignoring the owner, the last turn not recorded, the lifetime lengthened) are each caught.
- One existing test, `reveal-dialog.spec.ts` "EXPLORE MY GIFTS is unchanged", opens two conversations in one tab and had to clear the tab's stored id between them, because returning to `/discover` now resumes the previous conversation; its assertions are unchanged.
- Not covered: a screen-reader pass over the ideas section and over the restoring and error states (see `docs/NVDA_MANUAL_TEST_CHECKLIST.md`); behaviour across several backend processes.
