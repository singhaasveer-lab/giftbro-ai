# GiftBro 2.0 — Database Design

Status: DRAFT for approval. No schema changes have been applied.

## 1. Current schema (verified in `giftbro.db`)

- `recommendation_history(id, created_at, recipient, age, relationship, occasion, interests, personality, budget, selected_gifts)` — 51 rows
- `favorite_gifts(id, created_at, gift_name UNIQUE, category, price, match_score, description, personalization)` — 2 rows
- No users, no ownership, no foreign keys.

## 2. Principles

- Additive, reversible migrations (Alembic). No `DROP`/`ALTER … DROP` in the first migrations.
- One schema for SQLite (dev) and PostgreSQL (prod) via SQLAlchemy; Postgres-only features (pgvector, JSONB, partial indexes) isolated behind a thin layer.
- Every user-owned table has `user_id` and every query filters on it (IDOR prevention). In PostgreSQL, row-level security is an optional second layer.
- Money stored as integer minor units (paise) plus `currency`. No floats for prices.
- Timestamps stored in UTC (`timestamptz` on Postgres, ISO-8601 TEXT on SQLite).
- Primary keys: UUIDv7/UUID for user-visible objects (non-guessable); legacy integer IDs retained in `legacy_id`.
- Soft delete only where undo is useful; privacy deletion is a hard delete.

## 3. Tables

### Identity and access
```
users(id, email UNIQUE, password_hash, role CHECK IN ('user','admin'), display_name,
      email_verified_at, locale, created_at, last_login_at, disabled_at)
sessions(id, user_id→users, token_hash, created_at, expires_at, last_seen_at, ip_hash, user_agent)
login_attempts(id, email_hash, ip_hash, succeeded, at)               -- brute-force control
consents(id, user_id, kind CHECK IN ('memory','image_analysis','reminders','analytics'),
         granted, granted_at, withdrawn_at, text_version)
audit_log(id, actor_user_id, action, object_type, object_id, at, meta)   -- admin and privacy actions
```
Passwords: Argon2id. Session tokens are random, only a hash is stored. No plaintext tokens.

### Recipients and memory
```
recipients(id, user_id, name, relationship, birthday_month_day, age_band, notes_encrypted?,
           memory_enabled BOOL DEFAULT false, created_at, updated_at)
recipient_traits(recipient_id, trait CHECK IN ('minimalist','romantic','adventurous','creative',
                 'luxury','technology','sentimental','practical'), score REAL CHECK 0..1, source CHECK IN ('user','quiz','memory'))
recipient_memories(id, recipient_id, user_id, kind CHECK IN ('likes','dislikes','owns','allergy','style','note'),
                   text, source_conversation_id NULL, created_at, updated_at)
```
`recipient_memories` rows exist only when `memory_enabled` and a `memory` consent exist. Deleting a recipient cascades.

### Conversations
```
conversations(id, user_id, recipient_id NULL, title, created_at, updated_at, archived_at)
messages(id, conversation_id, role CHECK IN ('user','assistant','tool'), content, structured JSON NULL,
         model, tokens_in, tokens_out, created_at)
conversation_state(conversation_id PK, intent JSON, active_constraints JSON, last_result_ids JSON)
```
"Clear history" deletes `messages` and `conversation_state` rows for the chosen conversations.

### Catalogue
```
product_sources(id, name UNIQUE, kind CHECK IN ('seed_catalogue','feed','affiliate','retailer_api'),
                terms_url, refresh_ttl_seconds, enabled, last_success_at, last_error_at)
products(id, source_id→product_sources, source_product_id, kind CHECK IN ('concept','verified'),
         name, category, subcategory, description, price_minor, currency, availability
         CHECK IN ('in_stock','out_of_stock','unknown'), product_url NULL, image_url NULL,
         tags JSON, occasions JSON, relationships JSON, personality JSON,
         last_verified_at, created_at, updated_at, UNIQUE(source_id, source_product_id))
product_embeddings(product_id→products, model, model_version, dim, vector, created_at, PRIMARY KEY(product_id, model))
```
Postgres: `vector` column type (pgvector) plus an HNSW or IVFFlat index; SQLite: BLOB with brute-force search.
`product_url`/`image_url` are NULL unless supplied by the provider.

Link provenance (retailer links, see Product Spec 7.1) adds: `link_kind CHECK IN ('product','search')`, `link_verified_at`, `link_domain`. A `product` link without `link_verified_at` is invalid (CHECK constraint).

**Not created in 2.0 (scope decision):** carts, orders, order items, payments, payment methods, shipments, couriers, delivery events, addresses. Bundles and group contributions are planning records only and hold no payment data.

### Recommendations, wishlist, bundles
```
recommendation_runs(id, user_id, conversation_id NULL, recipient_id NULL, request JSON, profile_snapshot JSON,
                    engine_version, created_at)
recommendation_items(id, run_id, product_id, rank, score, score_breakdown JSON, explanation JSON, price_minor_at_time)
wishlists(id, user_id, name, recipient_id NULL, created_at)
wishlist_items(id, wishlist_id, product_id, note, added_at, UNIQUE(wishlist_id, product_id))
bundles(id, user_id, run_id NULL, budget_minor, total_minor CHECK (total_minor <= budget_minor), created_at)
bundle_items(bundle_id, product_id, quantity, price_minor_at_time)
```
`price_minor_at_time` preserves what the user saw even if the catalogue later changes.

### Occasions and reminders
```
occasions(id, user_id, recipient_id NULL, kind CHECK IN ('birthday','anniversary','wedding','festival','valentines','custom'),
          title, date, repeats_yearly BOOL, created_at)
reminders(id, occasion_id, user_id, offset_days, channel CHECK IN ('email','in_app'), enabled, last_sent_at)
```
Reminders require a `reminders` consent. Festival dates may come from a maintained reference table.

### Group gifting (P3)
```
group_gifts(id, owner_id, title, recipient_label, target_budget_minor, occasion_id NULL, status, created_at)
group_members(group_id, user_id NULL, invited_email_hash, role CHECK IN ('owner','member'), status, joined_at)
group_suggestions(id, group_id, product_id, proposed_by, votes)
group_contributions(id, group_id, member_id, amount_minor, note, recorded_at)   -- ledger only; no payment data
```
No card or bank fields exist. A future `payment_provider_ref` column is intentionally not created yet.

### Uploads (P3)
```
uploads(id, user_id, kind, storage_key, content_type, size_bytes, sha256, analysis JSON NULL, created_at, delete_after)
```
Stored outside any web root, served only through authorised endpoints.

## 4. Indexes (minimum)
`users(email)`, `sessions(token_hash)`, `recipients(user_id)`, `messages(conversation_id, created_at)`,
`products(source_id, source_product_id)`, `products(category)`, `products(price_minor)`,
`recommendation_runs(user_id, created_at)`, `occasions(user_id, date)`, `reminders(enabled, offset_days)`.

## 5. Legacy data mapping

| Legacy | Target | Rule |
|---|---|---|
| `favorite_gifts` (2 rows) | `products` (source = `seed_catalogue` match by name, else a `legacy` product) + `wishlist_items` in a default wishlist "Saved" | Assign to the owner account created at first sign-up/claim |
| `recommendation_history` (51 rows) | `recommendation_runs` with `request` JSON rebuilt from the columns; `selected_gifts` text split into items where names match the catalogue | Assign to the owner account; unmatched names kept in `request.legacy_selected_gifts` |
| `gifts.csv` (2,016 rows) | `products` (`kind='concept'`, `source='seed_catalogue'`, `price_minor = price*100`, `currency='INR'`) | Idempotent import keyed by a stable hash of name+category+occasion+relationship |

"Owner account" decision: the first account created through an explicit **claim legacy data** step. Until then, legacy rows are not visible to anyone. Nothing is deleted or reassigned silently.

## 6. Migration, backup and rollback procedure

1. **Pre-flight**: copy `giftbro.db` to a timestamped, read-only backup; verify with `PRAGMA integrity_check` and row counts (history 51, favorites 2 at time of writing).
2. **Dry run** on the copy; compare counts and checksums after migration.
3. **Additive migration** creates new tables; legacy tables are left untouched.
4. **Backfill** via idempotent scripts; each logs counts and skipped rows.
5. **Dual-run** period: Streamlit keeps reading the legacy tables while the new API reads the new ones.
6. **Cutover** only after parity tests pass and you approve. Legacy tables are retained (renamed with a `_legacy` suffix only on your instruction) for a retention window.
7. **Rollback**: restore the backup, or simply keep using the untouched legacy tables.
8. **PostgreSQL move** (if approved): `pg_dump` plan, schema created by Alembic, data copied with a verified script, row counts and spot checks, application pointed over via a single `DATABASE_URL`.
9. **Ongoing**: automated encrypted daily backups, restore drill each release, backups excluded from git and from any served path.

## 7. Retention and privacy

- Messages: kept until the user deletes them or, optionally, after a configurable window.
- Login attempts: 30 days. Sessions: expire and are purged.
- Uploads: deleted after analysis by default.
- Account deletion: hard-deletes the user's rows across all tables and writes a minimal audit entry.
- Data export: one JSON bundle per user.
- Logs never contain message text, memories, emails (hash only) or secrets.

## 8. Access control matrix (summary)

| Object | Owner | Other user | Admin |
|---|---|---|---|
| Recipients, memories, conversations, wishlists, bundles, uploads | read/write | none | none by default (support access only via audited break-glass) |
| Group gifts | owner full; members per role | none | none |
| Products and sources | read | read | write |
| Users | self | none | list/disable (no password or content access) |
