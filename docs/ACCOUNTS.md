# Accounts (roadmap Phase 5)

Status: implemented locally; **not production-ready** (see section 11). Anonymous use of GiftBro is unchanged and needs no account.

## 1. What exists

Registration, sign-in and sign-out; secure login sessions; per-user dashboard; recipient profiles with traits; consent-gated recipient
memory (off by default); persistent preferences; account export; account deletion; an admin API (users only); an explicit, disabled-by-default
claim of the pre-2.0 data. Not built here (later roadmap phases): wishlists, occasions and reminders, comparison, bundler, uploads, Studio.

## 2. Architecture

```
browser ──(same origin)──> Next.js  /api/account/[...path]  ──(X-API-Key, X-GiftBro-Auth)──> Python API  accounts/  ──> giftbro_accounts.db
          HttpOnly cookie  allow-list, Origin check,           deny-by-default API key       services, SQLite          (separate file)
          gb_auth          cookie <-> header                   + per-session CSRF token
```

* The browser never calls the Python API. The Next.js route holds the login cookie (HttpOnly; Secure on non-loopback hosts, named
  `__Host-gb_auth` when Secure; SameSite=Lax; Path=/; 30 days absolute) and forwards its value in `X-GiftBro-Auth`, a header a browser cannot send.
* The login session token never appears in a response body. The page receives only the user and a CSRF token, kept in memory.
* The anonymous session system (`gb_sid`, `ratelimit/`) is untouched and still identifies visitors for rate limiting, signed in or not.
* The Python API never sets cookies.

## 3. Storage

A separate SQLite file (`GIFTBRO_ACCOUNTS_DB`, default `giftbro_accounts.db`, git-ignored). **`giftbro.db` is never written to.**
Ordered, additive migrations (`accounts/db.py`): version 1 = users, sessions, login_attempts, consents, audit_log, recipients, recipient_traits,
recipient_memories, user_preferences; version 2 = legacy_claims and the owned copies of legacy rows; version 3 = password_resets; version 4 = `wishlist_items`, `gift_history` and `bundles` (section 9c); version 5 = `occasions` and `occasion_states` (section 9d). Before a migration touches an existing database
an encrypted, verified, timestamped backup is written (section 9f; without `GIFTBRO_BACKUP_KEY` the migration is refused). `rollback()` drops only the newer tables and is never run automatically; it backs up first.
`PRAGMA foreign_keys=ON` (all user data cascades from `users`) and `PRAGMA secure_delete=ON` (deleted text is zeroed in the file; a test found
that without this the e-mail address stayed readable after deletion).

**Deviation from the database design document:** that document describes one schema in SQLAlchemy/Alembic. This phase uses plain `sqlite3`, a small
migration runner and a separate file, to avoid adding dependencies mid-project and to leave the legacy database completely untouched. The service
layer is the only code that issues SQL, so a later move to PostgreSQL and Alembic changes one module.

## 4. Security properties (all covered by tests)

| Area | Behaviour |
|---|---|
| Passwords | Argon2id (`security.hash_password`); policy: 12 to 128 characters, mixed case, a digit, must not contain the e-mail name; changing it signs out every other session |
| Sessions | random 256-bit token; only its SHA-256 is stored; absolute expiry (30 days) and idle expiry (7 days); a new session on every login (no fixation); disabled accounts and deleted users lose all sessions |
| Sign-in | generic failure for unknown account, wrong password and disabled account (and an equalising dummy hash); lockout per (account, address) 5/15 min, per account 15/15 min, per address 40/15 min; the correct password is refused while locked; `Retry-After` is sent |
| Re-authentication | password required for change-password, delete-account and claim-legacy; wrong guesses count toward the same lockout |
| CSRF | layer 1 in Next.js: state-changing calls must be same-origin (Origin matches Host, else `Sec-Fetch-Site: same-origin`); layer 2 in the API: per-session HMAC token in `X-CSRF-Token` on every state-changing authenticated route |
| Object access | every query filters on `user_id`; another user's object is **404**, identical to a missing one |
| Admin | role `admin`; routes reject others (403) and are **not reachable from browsers** (not in the Next.js allow-list); administrators are created only with `python -m accounts.cli create-admin` (password typed at the terminal); admins see user rows, never content or hashes; cannot disable themselves or the last admin |
| Errors | the proxy forwards only a short `detail` and `code`; anything else becomes a generic 502 |
| Logs / records | login attempts store keyed hashes of e-mail and address only; the audit log holds actions, not content |
| Memory | off by default; needs BOTH the account-level consent and the per-recipient switch; withdrawing the consent or switching a recipient off deletes the notes, AND forgets any gifting conversation that used them (section 9b) |
| Deletion | password re-entry; a transaction removes every row (cascade); one non-personal audit entry remains (a keyed digest); a test scans the database file for the e-mail, id and content |
| Backups | encrypted, expire within 30 days (section 9f) |
| Export | one JSON document with the user's data; no password hash, token or CSRF value |

## 5. API (Python, behind `X-API-Key`; browsers use `/api/account/<path>` on the Next.js server)

`POST /auth/register`, `/auth/login`, `/auth/logout`, `GET /auth/me`, `POST /auth/password`, `POST /auth/claim-legacy`;
`PATCH /account/profile`, `GET|PUT /account/consents`, `GET|PUT /account/preferences`, `GET /account/export`, `DELETE /account`;
`GET /dashboard`; `GET|POST /recipients`, `GET|PATCH|DELETE /recipients/{id}`, `GET|POST|DELETE /recipients/{id}/memories`,
`PATCH|DELETE /recipients/{id}/memories/{mid}`;
`GET|POST /gifts`, `PATCH|DELETE /gifts/{id}`; `GET|POST /wishlist`, `PATCH|DELETE /wishlist/{id}`, `POST /wishlist/{id}/to-history`;
`GET|POST /bundles`, `GET|PATCH|DELETE /bundles/{id}`, `POST /bundles/{id}/duplicate` (section 9c);
`GET|POST /occasions`, `GET|PATCH|DELETE /occasions/{id}`, `POST /occasions/{id}/reminder`, `GET /reminders` (section 9d); `GET /admin/users`, `POST /admin/users/{id}/disable|enable`.
Bodies are strict (unknown fields are rejected, so `{"role": "admin"}` at registration is a 422).

## 5a. Password reset by e-mail

**Delivery status: NOT CONFIGURED** in the project as delivered: no SMTP settings exist (checked: no e-mail provider, library or variable was present).
Until `GIFTBRO_SMTP_HOST`, `GIFTBRO_SMTP_FROM`, `GIFTBRO_PUBLIC_URL` and (unless the host is localhost) `GIFTBRO_SMTP_USERNAME` / `GIFTBRO_SMTP_PASSWORD` are all set,
`GET /auth/password-reset/status` reports `available: false`, a request is answered `503 email_not_configured`, **no token is created and no e-mail is attempted**,
and the page tells the visitor honestly. The integration is provider-neutral SMTP (Python standard library, no vendor SDK, no paid service): STARTTLS or implicit TLS
with certificate and host-name verification; `none` is accepted for a localhost relay only; the public address must be https (http for localhost only).

| Property | Behaviour |
|---|---|
| Token | 256 random bits (`secrets.token_urlsafe(32)`); only its SHA-256 is stored (the raw token is not in the database file); one live token per account |
| Expiry / single use | 30 minutes by default; consumed atomically (`UPDATE ... WHERE used_at IS NULL`, exactly one of 12 concurrent attempts succeeds); expired, used, unknown and malformed tokens return the identical `400 invalid_reset_token` |
| Link | `https://site/reset-password#token=...`: a URL fragment, never sent to any server, log or referrer; the page removes it from the address bar after reading it |
| On success | new password (policy checked first, so a typo does not burn the link); every session of the account ends; other pending links are cancelled; the login lockout is lifted; audit entry without the token |
| No enumeration | the request answers `202` with the same message for existing, unknown, malformed and disabled addresses; the e-mail is sent after the response; repeated requests for one account (3 per hour) are dropped silently |
| Rate limits | per account (above), per real client address (20 per hour, `429`); skipped for shared/loopback addresses by the deferred-per-address decision; plus the general per-session limits |
| Logging | the mailer logs only that a delivery failed and the exception class; never the recipient, subject, link, token, SMTP user or password (tested) |
| Other | changing the password normally cancels pending links; deleting the account deletes its tokens; spent/expired tokens are purged |

Schema impact: one **additive** table, `password_resets` (migration 3), applied automatically with a backup the first time an existing accounts database is opened.
No existing table changes. The real accounts database does not exist yet (no account has been created), so nothing real is migrated. Rollback (`accounts.db.rollback`) drops only that table.

## 6. Environment variables (also in `.env.example`)

`GIFTBRO_ACCOUNTS_DB`, `GIFTBRO_REGISTRATION_ENABLED`, `GIFTBRO_AUTH_SESSION_DAYS`, `GIFTBRO_AUTH_IDLE_HOURS`, `GIFTBRO_AUTH_LOCKOUT_MINUTES`,
`GIFTBRO_AUTH_FAILS_PER_ACCOUNT_IP`, `GIFTBRO_AUTH_FAILS_PER_ACCOUNT`, `GIFTBRO_AUTH_FAILS_PER_IP`, `GIFTBRO_REGISTER_PER_HOUR`,
`GIFTBRO_MAX_RECIPIENTS`, `GIFTBRO_MAX_MEMORIES`, `GIFTBRO_LEGACY_CLAIM_ENABLED`, `GIFTBRO_LEGACY_DB`; password reset: `GIFTBRO_SMTP_HOST`, `GIFTBRO_SMTP_PORT`, `GIFTBRO_SMTP_USERNAME`, `GIFTBRO_SMTP_PASSWORD`, `GIFTBRO_SMTP_FROM`, `GIFTBRO_SMTP_SECURITY`, `GIFTBRO_SMTP_TIMEOUT_SECONDS`, `GIFTBRO_PUBLIC_URL`, `GIFTBRO_RESET_TOKEN_MINUTES`, `GIFTBRO_RESET_PER_EMAIL_PER_HOUR`, `GIFTBRO_RESET_PER_HOUR_PER_IP`. Frontend (optional): `GIFTBRO_AUTH_COOKIE_NAME`.
No new secret: the HMAC key is the existing `GIFTBRO_SESSION_SECRET` (domain-separated for CSRF tokens, address hashes and e-mail hashes).

## 7. Local development

```powershell
# create the first administrator (optional)
.\venv\Scripts\python.exe -m accounts.cli create-admin --email you@example.com
# apply / inspect migrations (a backup is written first when the database already exists)
.\venv\Scripts\python.exe -m accounts.cli migrate
```
Start the API and the Next.js server as usual; open `/dashboard`. The account database is created on first use.

## 8. Legacy data claim

Disabled by default (`GIFTBRO_LEGACY_CLAIM_ENABLED=0`). When enabled, any signed-in user can, once, after re-entering the password, copy the pre-2.0
history and favourites into their account. The claim is global and one-time; the legacy file is opened read-only and is byte-identical afterwards
(tested). Deleting the owning account deletes the copies; the legacy file is unaffected, so it can be claimed again.

## 9. Known limitations and decisions still open

* **Password reset is implemented but NOT CONFIGURED** (section 5a): until SMTP settings exist, forgotten passwords cannot be recovered. **E-mail verification at sign-up is still not built**, so an address is not proven to belong to the person; registration therefore reveals whether an address is already registered (409), limited by the sign-up rate limit.
* The consent wording is a **draft** (open decision from the roadmap); its version is stored with each consent.
* Per-address limits for accounts are deferred for shared addresses (section 9a). In-memory rate limits (register, general per-session) share the single-instance limits of `docs/RATE_LIMITING.md`. The sign-in lockout is stored in the database and survives restarts.
* SQLite is a single-writer store. It suits local use and small deployments; a multi-instance deployment needs the PostgreSQL move from the database design.
* Sessions cannot be listed or revoked individually from the UI yet; "change password" signs out all other sessions.
* The dashboard shows real recipients, preferences and choices. Occasions, wishlists and saved conversations are shown as "not built yet" (no sample data).
* **Saved recipient profiles now shape gift discovery, but only when a signed-in person chooses one** (section 9b). Account-level **preferences** (default budget, excluded categories and brands, preferred retailers) are still stored and do **not** influence recommendations: they belong to the person, not the recipient, and a budget must be confirmed for each gift.

## 9a. Phase 5 review findings (2026-11-22)

Decisions and open items:
* **Shared-address lockout (denial of service): DECIDED, deferred.** With every visitor behind one address, a per-address counter covers everyone
  (one visitor's 40 failed sign-ins locked another user out). Decision (2026-11-22): per-address limits are not applied to shared/loopback addresses
  until hosting is chosen. The per-address and per-(account, address) lockout scopes and the per-address sign-up cap are skipped for such addresses;
  the **per-account lockout (15 failures per 15 minutes) still applies**. They apply normally to real client addresses and when
  `GIFTBRO_ENFORCE_SHARED_IP_LIMITS=1`. **Per-address protection is therefore not fully operational** and stays pending hosting selection and
  trusted-proxy configuration; see `docs/RATE_LIMITING.md` section 4. Consequence today: sign-ups are not capped per address and password guessing is limited per account only.
* **Conversations belong to an anonymous browser session, and, only if a saved profile is chosen, also to that account.** An ordinary discovery conversation belongs to the
  ANONYMOUS session that created it (the signed `gb_sid` cookie, see `docs/GIFTBRO_2_0_LIVE_DISCOVERY.md` section 5b), signed in or not: its unguessable id is accepted
  only from that session, and only for two hours. A conversation in which a signed-in person chose a saved recipient (section 9b) is bound to that account as well.
  Saving conversations to an account so that they follow a person across devices is still not built.
* Secure cookie on `https://localhost` is not set (loopback exemption), same as the anonymous cookie; the trusted-HTTPS verification is still NOT TESTED.

Fixed during the review (each with a regression test):
* A failed sign-in attempt from an already signed-in browser cleared its valid login cookie (the proxy treated every 401 as an ended session).
* Form fields had no visible edge on their cream-on-sage cards (invisible inputs); the form cards are now cream. Guard: `form fields are visually distinguishable`.
* The Dashboard navigation item still said "preview".

## 9b. Gift discovery reads saved recipients (recipient intelligence)

Full design: `docs/GIFTBRO_2_0_LIVE_DISCOVERY.md` section 5c. What this means for the account system:

* **One door.** Discovery reads a recipient only through `Accounts.discovery_profile(user_id, recipient_id)`. It returns a fixed set of fields (name, relationship, trait scores with
  who recorded them, and consented memory of kinds likes, dislikes, allergy, owns, style) and nothing else: **no e-mail, birthday, age band, "note" memories, timestamps or other ids**.
  Another account's recipient is a 404, exactly like a missing one.
* **Consent is re-checked on every read.** Memory is returned only when BOTH the account-level `memory` consent and the recipient's own switch are on, independent of any cleanup
  (a test inserts a memory row while the consent is off and confirms it is not returned).
* **Explicit choice only.** Being signed in reads nothing. A person previews a recipient, then chooses to use it; each use writes an audit entry (`recipient_used_in_discovery`: an action, never content).
* **Erasure hooks (`accounts/hooks.py`).** Discovery copies a few saved details into a conversation held in server memory. The account service tells discovery to forget those conversations
  when the person **signs out** (this browser's conversations only), **withdraws the memory consent** or **switches a recipient's memory off** (conversations that used memory),
  **deletes a recipient** (that recipient's conversations) or **deletes the account** (all of them). A failing handler never breaks the account operation, and nothing identifying is logged.

## 9c. Gift history, the wishlist and saved bundles (migration v4)

Full behaviour: `docs/GIFTBRO_2_0_LIVE_DISCOVERY.md` sections 5d to 5i. What this means for the account system:

* **Three additive tables, one migration.** `wishlist_items`, `gift_history` and `bundles` (`accounts/db.py`, version 4). Nothing existing is altered or dropped. Money columns hold only what the person typed
  (`gift_history.amount_minor`) or a suggested share of a budget (inside a bundle's JSON); **no column holds a retailer, product link, price, rating, stock or product image**, and the service refuses a payload that tries to carry one.
* **Ownership.** Every query filters on `user_id`; another account's gift, wishlist item, bundle or recipient is a 404, identical to a missing one. A gift may link a wishlist item only if it is the same account's.
  Deleting a recipient deletes their gift history, wishlist items and bundles too (section 9g); deleting a wishlist item keeps a history entry that came from it.
* **Consent.** Gift history is the person's own record, not memory, so it does not depend on the memory consent. It is never sent to an AI model, and discovery reads it only to flag a possible repeat.
* **CSRF and rate limits.** Every state-changing route uses the same CSRF check and request limits as the other account routes. The Next.js allow-list (`frontend/lib/auth-proxy.ts`) lists exactly these paths. The proxy does not forward query strings, so the page filters the (size-capped) lists itself; the API also accepts filters for direct callers.
* **Audit log.** `gift_recorded`, `wishlist_added` and `bundle_saved` record the action and object id, never a title or note.
* **Export and deletion.** `GET /account/export` includes `gift_history`, `wishlist` and `bundles`; deleting the account removes them (cascade, `secure_delete`).

### Back up and roll back migration v4

```powershell
# apply (an encrypted backup of an existing database is written first; set GIFTBRO_BACKUP_KEY, section 9f)
.\venv\Scripts\python.exe -m accounts.cli migrate
# roll back ONLY version 4 (manual; never automatic). It backs up first (pre-rollback-v4), then drops bundles, gift_history and wishlist_items.
.\venv\Scripts\python.exe -c "from pathlib import Path; from accounts import db; print(db.rollback(Path('giftbro_accounts.db'), 3))"
```
Rolling back destroys the gift history, wishlist and bundles in that file (the backup keeps them). To restore, stop the API and copy the backup over the database. The legacy `giftbro.db` is never touched by any of this.

## 9d. Gift calendar (migration v5)

Behaviour: `docs/GIFTBRO_2_0_LIVE_DISCOVERY.md` section 5j. For the account system:

* **Two additive tables.** `occasions` (date-only: month, day, year; reminder intervals; active; `source` = `manual` or `recipient_birthday`) and `occasion_states` (per occurrence date: handled, dismissed stage, snoozed until). Nothing existing changes.
* **A saved birthday is used only on request.** A `recipient_birthday` occasion stores **no date**; it reads the recipient's birthday, so editing or clearing the birthday changes or stops it. One per recipient.
* **Consent.** Reminders are shown, dismissed or snoozed only while the account's `reminders` consent is on (off by default; the memory consent does not turn it on). Occasions and "handled" are the person's own record and work without it. Withdrawing the consent stops reminders and deletes nothing.
* **Ownership and CSRF.** Every query filters on `user_id`; someone else's occasion or recipient is the same 404 as a missing one; every write needs the CSRF token. No anonymous route returns occasion data.
* **Today.** The browser sends the person's own date (`?today=`, the only query string the proxy forwards, and only on calendar paths). The API ignores it unless it is within one day of its UTC date.
* **Cascade, export, audit.** Deleting a recipient or the account deletes their occasions and states; the export includes `occasions` and `reminder_actions`; the audit log records `occasion_saved` with an id only.

### Back up, apply and roll back migration v5

The API applies pending migrations when it first opens the accounts database, and writes an encrypted backup first when the database already has a schema (section 9f). To do it deliberately, with the API stopped:

```powershell
.\venv\Scripts\python.exe -m accounts.cli migrate
# roll back ONLY version 5 (manual; never automatic). Backs up first (pre-rollback-v5), then drops occasion_states and occasions.
.\venv\Scripts\python.exe -c "from pathlib import Path; from accounts import db; print(db.rollback(Path('giftbro_accounts.db'), 4))"
```
Rolling back destroys the calendar in that file (the backup keeps it). Note that starting the current API again re-applies v5: run older code if you need to stay on v4.

## 9e. Consent and privacy wording: a PRODUCT DRAFT that needs human review

The wording below is written to be clear; it has **not** had legal or regulatory review and claims no compliance or certification. The stored consent version is `draft-2026-11-28` (`CONSENT_TEXT_VERSION`); consents given under the earlier draft keep their old version string and are not re-requested (a decision for the reviewer).

| Place | What it tells the person |
|---|---|
| Privacy, "Remember details about recipients" | what is stored (notes typed or approved), that it shapes suggestions when a recipient is used, that it is not sent to an AI model, the per-recipient switch, and that turning it off deletes every note |
| Privacy, "In-app occasion reminders" | which data is used (calendar dates and chosen days), that reminders appear only on the site, that a saved birthday is used only if added, and that turning it off stops reminders while occasions stay until deleted |
| Privacy, "What GiftBro stores, why, and how to delete it" | each kind of stored data, its use, whether it affects suggestions, and how to delete it |
| Recipient form | a birthday is not used for suggestions and sets no reminder unless added to the calendar; memory stores and uses typed or approved details |
| Calendar | what is stored and used; reminder choices are never pre-selected; nothing is e-mailed or pushed |
| Plan offer in Discover | exactly what "use the saved profile" reads, that it applies to this conversation only, and the alternative without it |

Open questions for the reviewer: whether re-consent is needed on wording changes; retention periods; whether gift history needs its own switch (today it is the person's own record, used only to point out repeats when they use a recipient); the age-related wording for recipients who are children.

No new category of personal data is collected beyond the occasions the person enters.

**Revised 2026-11-28.** Each consent now says what is used, why, and how to withdraw; the explainer adds copies inside saved items, what deleting one recipient keeps, the optional Gemini use for chats without saved details, browser-only hearts, the audit note kept after deletion and server backups. The recipient delete confirmation now matches what is actually removed.

**Decided on 2026-11-29 and implemented:** withdrawing memory removes copies from saved items (9g); deleting a recipient deletes everything linked to them (9g); GiftBro's backups are encrypted and expire within 30 days (9f). The stored wording version is now `draft-2026-11-29`. **The wording is still a draft that needs human review.** Items a reviewer must also settle (no privacy notice or terms at sign-up, no e-mail verification, age, details about third parties, allergies, retention) are listed in `docs/PRODUCTION_DEPLOYMENT_CHECKLIST.md`, section 8.

## 9f. Backup retention policy

**Policy.** Backups of the accounts database are kept at most **30 days**, are **encrypted at rest**, and are removed automatically.

| Rule | How it works (`accounts/backups.py`) |
|---|---|
| When a backup is made | before migrating or rolling back a database that already has a schema, and on demand |
| Encryption | AES-256-GCM (the `cryptography` package) with your key; the snapshot is taken in memory, so no plain copy touches the disk |
| Verification | each new file is read back, decrypted, compared with the snapshot and integrity-checked; otherwise it is removed and the operation fails |
| No key | a migration or rollback of an existing database is **refused** (nothing is changed or copied). A brand-new database needs no backup |
| Retention | `GIFTBRO_BACKUP_RETENTION_DAYS`, 1 to 30 (default 30; larger values are rejected). A file is removed one clean-up interval **before** the limit |
| When clean-up runs | at API start, every `GIFTBRO_BACKUP_CLEANUP_HOURS` (default 6, 1 to 23) while the API runs, when the accounts service first opens, after each new backup, and with the `cleanup` command |
| What it may delete | only regular files named exactly like a backup of **this** accounts database in the backup folder (`<db>.bak-<14 digits>-<tag>[.enc]`). Never the active database, the legacy `giftbro.db`, anything in `legacy-db-backups`, links or other files |
| Logs | counts only: no paths, names, keys or personal data |
| Age | the earlier of the time in the file name and the time sealed (authenticated) inside it, so renaming or copying does not extend it |

**Limits that matter.**
* Files are removed only while something runs the clean-up. A server that is **switched off** removes expired files when it next starts, so run `cleanup` from a scheduled task if the API may be stopped for long.
* Copies made by anything else (manual file copies, host or disk snapshots, cloud sync) are **outside this policy**. Configure the hosting provider to match.
* **The three preserved legacy backups** (`giftbro.db.bak-20261122-185417` and the two files in `legacy-db-backups`) are deliberately untouched: they are **not encrypted and do not expire**. They hold data from before accounts existed. Deciding what happens to them is the owner's call.
* Losing the key makes the backups unreadable. Keeping the key next to the backups defeats the encryption: store it separately (a password manager or the host's secret store). Rotating the key leaves older files unreadable by the new one (they still expire); the privacy page then reports "could not verify".
* Backups restored by hand are unencrypted files: protect and delete them. **Restoring brings back data people deleted after the backup was made**; re-apply those deletions before serving it.

```powershell
.\venv\Scripts\python.exe -m accounts.backups key       # print a new key; set it as GIFTBRO_BACKUP_KEY (it is not saved for you)
.\venv\Scripts\python.exe -m accounts.backups create    # back up now
.\venv\Scripts\python.exe -m accounts.backups list      # ages, and whether every file verifies
.\venv\Scripts\python.exe -m accounts.backups verify
.\venv\Scripts\python.exe -m accounts.backups cleanup
.\venv\Scripts\python.exe -m accounts.backups restore <file.enc> <new-database-file>   # never overwrites
```

The privacy page asks `GET /account/data-retention` and says copies "were checked and are encrypted" only when every existing file decrypted successfully at that moment.

## 9g. Memory withdrawal and recipient deletion

**Withdrawal** (account memory consent off, a recipient's memory switch off, or "forget everything") deletes the notes as before, ends chats that drew on them (including chats where the profile was later removed), and in the same transaction removes their copies from saved items (`accounts/scrub.py`). Forgetting or editing **one** note removes the copies of that note's old words.

| Removed or rewritten (generated by GiftBro) | Kept (the person's own, or the item itself) |
|---|---|
| explanation lines (reasons, why, materials, steps, presentation, personalisation) that mention the note, and "saved interest" / "you saved this" lines | every wishlist item, concept, bundle and history entry |
| a concept's generated description, title and component names that mention it; copies of that title in bundles and history | notes, and titles, descriptions or component names the person typed or changed |
| a generated bundle line's category | gift names ("Gardening tool set"), amounts, dates, priorities |

Matching uses the note's own words (whole words, simple plurals). It can remove an explanation that used the same word for another reason; it cannot recognise a **paraphrase** ("gardener" for "gardening"), a synonym, or words the person copied into their own text.

**Deleting a recipient.** `GET /recipients/{id}/deletion-preview` returns the number of records of each type; the page lists them and requires a tick. `DELETE /recipients/{id}` requires `{"confirm": true, "expected_total": n}` and answers 409 if the records changed since the preview. It deletes the profile, traits, memories, gift history, occasions and reminder actions, wishlist items and bundles linked to that recipient, ends their chats, removes copies of their notes and references to deleted items from other records, and removes audit entries naming their ids (one keyed digest records that a deletion happened). A wishlist item or bundle that was **moved to another person or to nobody** is no longer theirs: it is kept and cleaned, not deleted, so its gift name or the person's own wording may still mention them. Free-text names in the claimed pre-account history are not linked to a recipient and are not removed.

## 10. Tests

* `tests/test_accounts.py`: 55 tests (migrations, registration, sign-in and lockout, sessions, CSRF, consents, recipients and memories, IDOR on every object operation, preferences, dashboard, export, deletion, admin, legacy claim, and the same rules over HTTP).
  Six in-memory mutants (owner filter removed, CSRF always true, lockout off, consent not enforced, secure-delete removed, session expiry ignored) are each caught.
* `tests/test_privacy.py` (withdrawal across all six pillars, recipient deletion, backup encryption, retention and clean-up safety).
* `tests/test_occasions.py` (date rules including 29 February, saved birthdays, reminders, consent, ownership, CSRF, export and erasure, planning in discovery).
* `tests/test_gifting.py` (history, wishlist and bundle storage, ownership, CSRF, export, audit) and `tests/test_gifting_tools.py` (see `docs/GIFTBRO_2_0_LIVE_DISCOVERY.md` section 10).
* `frontend/e2e/auth-proxy-unit.spec.ts` (5 tests), `frontend/e2e/accounts.spec.ts` (15 tests): the proxy allow-list, same-origin rule, cookie flags, CSRF, lockout, IDOR and the real account pages (Playwright; use a folder that OneDrive does not sync, see `docs/RATE_LIMITING.md` section 13).

## 11. Not production-ready until

Trusted-HTTPS cookie verification, real NVDA testing of the new pages, e-mail verification and password reset, an agreed consent wording, a hosting decision
(database and proxy trust), and the Stage B items still marked NOT TESTED in `docs/STAGE_B_TEST_REGISTER.md`.
