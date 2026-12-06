"""SQLite storage for accounts: connections and ordered, ADDITIVE, reversible migrations.

* The account database is a SEPARATE file from the legacy `giftbro.db`; the legacy file is never written to by this package.
* Migrations only add tables and indexes. Before applying one to an existing, non-empty database a timestamped backup copy is
  made. Each migration has an explicit rollback that drops ONLY the tables it created; rollback is never run automatically.
* Foreign keys are enforced and every user-owned table cascades on user deletion, so "delete my account" removes every row, and
  `secure_delete` zeroes the freed pages so the deleted text is not recoverable from the file.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional

from . import backups

TRAITS = ("minimalist", "romantic", "adventurous", "creative", "luxury", "technology", "sentimental", "practical")
CONSENT_KINDS = ("memory", "image_analysis", "reminders", "analytics")
MEMORY_KINDS = ("likes", "dislikes", "owns", "allergy", "style", "note")


def _q(values) -> str:
    return ", ".join(f"'{v}'" for v in values)


_V1 = f"""
CREATE TABLE users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
    display_name TEXT,
    email_verified_at TEXT,
    locale TEXT,
    created_at TEXT NOT NULL,
    last_login_at TEXT,
    password_changed_at TEXT,
    disabled_at TEXT
);
CREATE TABLE sessions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    ip_hash TEXT,
    user_agent TEXT
);
CREATE INDEX idx_sessions_user ON sessions(user_id);
CREATE TABLE login_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email_hash TEXT NOT NULL,
    ip_hash TEXT NOT NULL,
    succeeded INTEGER NOT NULL CHECK (succeeded IN (0, 1)),
    at TEXT NOT NULL
);
CREATE INDEX idx_login_attempts_email ON login_attempts(email_hash, at);
CREATE INDEX idx_login_attempts_ip ON login_attempts(ip_hash, at);
CREATE TABLE consents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ({_q(CONSENT_KINDS)})),
    granted INTEGER NOT NULL CHECK (granted IN (0, 1)),
    granted_at TEXT,
    withdrawn_at TEXT,
    text_version TEXT NOT NULL,
    UNIQUE (user_id, kind)
);
CREATE TABLE audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_user_id TEXT,
    action TEXT NOT NULL,
    object_type TEXT,
    object_id TEXT,
    at TEXT NOT NULL,
    meta TEXT
);
CREATE INDEX idx_audit_actor ON audit_log(actor_user_id, at);
CREATE TABLE recipients (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    relationship TEXT,
    birthday_month_day TEXT,
    age_band TEXT CHECK (age_band IS NULL OR age_band IN ('child', 'teen', 'young_adult', 'adult', 'middle_age', 'senior')),
    memory_enabled INTEGER NOT NULL DEFAULT 0 CHECK (memory_enabled IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX idx_recipients_user ON recipients(user_id);
CREATE TABLE recipient_traits (
    recipient_id TEXT NOT NULL REFERENCES recipients(id) ON DELETE CASCADE,
    trait TEXT NOT NULL CHECK (trait IN ({_q(TRAITS)})),
    score REAL NOT NULL CHECK (score >= 0 AND score <= 1),
    source TEXT NOT NULL DEFAULT 'user' CHECK (source IN ('user', 'quiz', 'memory')),
    PRIMARY KEY (recipient_id, trait)
);
CREATE TABLE recipient_memories (
    id TEXT PRIMARY KEY,
    recipient_id TEXT NOT NULL REFERENCES recipients(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ({_q(MEMORY_KINDS)})),
    text TEXT NOT NULL,
    source_conversation_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX idx_memories_recipient ON recipient_memories(recipient_id);
CREATE TABLE user_preferences (
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    data TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

_V1_DOWN = """
DROP TABLE IF EXISTS user_preferences;
DROP TABLE IF EXISTS recipient_memories;
DROP TABLE IF EXISTS recipient_traits;
DROP TABLE IF EXISTS recipients;
DROP TABLE IF EXISTS audit_log;
DROP TABLE IF EXISTS consents;
DROP TABLE IF EXISTS login_attempts;
DROP TABLE IF EXISTS sessions;
DROP TABLE IF EXISTS users;
"""

# Copies of pre-2.0 data that one explicit, owner-enabled "claim" gives to ONE account. The legacy tables themselves are untouched.
_V2 = """
CREATE TABLE legacy_claims (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    claimed_at TEXT NOT NULL,
    history_rows INTEGER NOT NULL,
    favorites_rows INTEGER NOT NULL
);
CREATE TABLE owned_legacy_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    legacy_id INTEGER,
    created_at TEXT,
    recipient TEXT, age INTEGER, relationship TEXT, occasion TEXT, interests TEXT, personality TEXT,
    budget INTEGER, selected_gifts TEXT
);
CREATE INDEX idx_owned_history_user ON owned_legacy_history(user_id);
CREATE TABLE owned_legacy_favorites (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    legacy_id INTEGER,
    created_at TEXT,
    gift_name TEXT, category TEXT, price REAL, match_score REAL, description TEXT, personalization TEXT
);
CREATE INDEX idx_owned_favorites_user ON owned_legacy_favorites(user_id);
"""

_V2_DOWN = """
DROP TABLE IF EXISTS owned_legacy_favorites;
DROP TABLE IF EXISTS owned_legacy_history;
DROP TABLE IF EXISTS legacy_claims;
"""

# Password-reset tokens: only the SHA-256 of a token is stored, each token is single-use and expires. ADDITIVE: one new table.
_V3 = """
CREATE TABLE password_resets (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT
);
CREATE INDEX idx_password_resets_user ON password_resets(user_id, created_at);
"""

_V3_DOWN = """
DROP TABLE IF EXISTS password_resets;
"""

# Gifting: the gift history, the unified wishlist and saved bundles. ADDITIVE: three new tables, nothing existing changes.
#
# Deliberately NO retailer, product link, price, rating, image-of-a-product or availability columns anywhere: GiftBro does not hold retailer
# data, so nothing here can ever be mistaken for a verified product. A wishlist item is an IDEA, a MANUAL entry, a Gift Studio CONCEPT or a
# BUNDLE. Money appears in exactly two ways and they are never merged: an amount the PERSON typed (a gift's manual amount, a bundle item's
# own price or confirmed amount), and an allocation GiftBro SUGGESTED (a share of a budget, never a price).
_V4 = """
CREATE TABLE wishlist_items (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    recipient_id TEXT REFERENCES recipients(id) ON DELETE SET NULL,
    item_type TEXT NOT NULL CHECK (item_type IN ('idea', 'manual', 'concept', 'bundle')),
    title TEXT NOT NULL,
    description TEXT,
    category TEXT,
    occasion TEXT,
    priority TEXT NOT NULL DEFAULT 'medium' CHECK (priority IN ('low', 'medium', 'high')),
    note TEXT,
    status TEXT NOT NULL DEFAULT 'saved' CHECK (status IN ('saved', 'purchased')),
    source_label TEXT,
    payload TEXT,
    dedupe_key TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX idx_wishlist_unique ON wishlist_items(user_id, COALESCE(recipient_id, ''), dedupe_key);
CREATE INDEX idx_wishlist_user ON wishlist_items(user_id, created_at);
CREATE TABLE gift_history (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    recipient_id TEXT NOT NULL REFERENCES recipients(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    category TEXT,
    status TEXT NOT NULL CHECK (status IN ('considering', 'planned', 'purchased', 'given')),
    occasion TEXT,
    event_date TEXT,
    note TEXT,
    amount_minor INTEGER CHECK (amount_minor IS NULL OR amount_minor >= 0),
    image_url TEXT,
    wishlist_item_id TEXT REFERENCES wishlist_items(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX idx_gift_history_recipient ON gift_history(recipient_id, event_date);
CREATE INDEX idx_gift_history_user ON gift_history(user_id);
CREATE TABLE bundles (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    recipient_id TEXT REFERENCES recipients(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    occasion TEXT,
    budget_minor INTEGER NOT NULL CHECK (budget_minor >= 0),
    size INTEGER NOT NULL CHECK (size >= 1),
    items TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX idx_bundles_user ON bundles(user_id, created_at);
"""

_V4_DOWN = """
DROP TABLE IF EXISTS bundles;
DROP TABLE IF EXISTS gift_history;
DROP TABLE IF EXISTS wishlist_items;
"""

# Gift calendar: occasions and what the person did with each reminder. ADDITIVE: two new tables, nothing existing changes.
#
# Dates are DATE-ONLY (month, day and, where it matters, year; occurrences as YYYY-MM-DD text), so no timezone can move a birthday. An occasion with
# source 'recipient_birthday' stores NO date of its own: it reads the recipient's saved birthday, and exists only because the person asked for it.
_V5 = """
CREATE TABLE occasions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    recipient_id TEXT REFERENCES recipients(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('birthday', 'anniversary', 'festival', 'milestone', 'custom')),
    source TEXT NOT NULL DEFAULT 'manual' CHECK (source IN ('manual', 'recipient_birthday')),
    month INTEGER CHECK (month IS NULL OR month BETWEEN 1 AND 12),
    day INTEGER CHECK (day IS NULL OR day BETWEEN 1 AND 31),
    year INTEGER CHECK (year IS NULL OR year BETWEEN 1900 AND 2200),
    recurring INTEGER NOT NULL DEFAULT 1 CHECK (recurring IN (0, 1)),
    note TEXT,
    remind_days TEXT NOT NULL DEFAULT '[]',
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX idx_occasions_user ON occasions(user_id);
CREATE UNIQUE INDEX idx_occasions_birthday ON occasions(user_id, recipient_id) WHERE source = 'recipient_birthday';
CREATE TABLE occasion_states (
    occasion_id TEXT NOT NULL REFERENCES occasions(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    occurrence_date TEXT NOT NULL,
    handled_at TEXT,
    dismissed_stage INTEGER,
    snoozed_until TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (occasion_id, occurrence_date)
);
"""

_V5_DOWN = """
DROP TABLE IF EXISTS occasion_states;
DROP TABLE IF EXISTS occasions;
"""

MIGRATIONS: list[tuple[int, str, str, str]] = [
    (1, "accounts_recipients_consents", _V1, _V1_DOWN),
    (2, "legacy_claim", _V2, _V2_DOWN),
    (3, "password_resets", _V3, _V3_DOWN),
    (4, "gifting_history_wishlist_bundles", _V4, _V4_DOWN),
    (5, "gift_calendar", _V5, _V5_DOWN),
]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def now_iso() -> str:
    return iso(utcnow())


def parse_iso(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def _open(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    # Overwrite deleted content with zeros instead of leaving it in free pages: "delete my account" must really erase the data.
    conn.execute("PRAGMA secure_delete = ON")
    return conn


@contextmanager
def connect(path: Path) -> Iterator[sqlite3.Connection]:
    """One connection per unit of work; commits on success and rolls back on any error."""
    conn = _open(path)
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def current_version(path: Path) -> int:
    if not Path(path).exists():
        return 0
    conn = _open(path)
    try:
        row = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='schema_migrations'").fetchone()
        if not row:
            return 0
        v = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
        return int(v or 0)
    finally:
        conn.close()


def backup(path: Path, tag: str, policy: Optional[backups.BackupPolicy] = None) -> Path:
    """An encrypted, verified backup (see accounts/backups.py). Raises BackupError, changing nothing, when no key is configured."""
    return backups.create(Path(path), tag, policy or backups.BackupPolicy.from_env())


def _statements(script: str) -> Iterator[str]:
    """The script's statements one at a time, so they can run inside ONE transaction (`executescript` commits whatever is open)."""
    buffer = ""
    for piece in script.split(";"):
        buffer += piece + ";"
        if sqlite3.complete_statement(buffer):
            if buffer.strip(" \t\r\n;"):
                yield buffer
            buffer = ""


@contextmanager
def _schema_change(path: Path) -> Iterator[sqlite3.Connection]:
    """One change of the schema. The write lock is taken first, so only one process changes the schema at a time (the others wait, then see
    the new version). Tables and their version record are committed together: an interruption at any point leaves the database exactly as
    it was."""
    conn = _open(path)
    conn.isolation_level = None  # transactions are written out here, never implied
    try:
        conn.execute("PRAGMA busy_timeout = 60000")
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()


def _version(conn: sqlite3.Connection) -> int:
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'").fetchone():
        return 0
    return int(conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0] or 0)


def migrate(path: Path, target: int | None = None, policy: Optional[backups.BackupPolicy] = None) -> list[int]:
    """Apply pending migrations in order. Returns the versions applied. Backs up an existing database first."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    want = target if target is not None else MIGRATIONS[-1][0]
    if not any(current_version(path) < m[0] <= want for m in MIGRATIONS):
        return []
    applied: list[int] = []
    failure: Optional[Exception] = None
    with _schema_change(path) as conn:
        have = _version(conn)  # read again under the lock: another process may have done the work while this one waited
        pending = [m for m in MIGRATIONS if have < m[0] <= want]
        if not pending:
            return []
        if have > 0:
            backup(path, f"v{have}", policy)
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)")
        for version, name, up, _down in pending:
            conn.execute("SAVEPOINT migration")  # a migration that fails is undone on its own; the ones before it are kept
            try:
                for statement in _statements(up):
                    conn.execute(statement)
                conn.execute("INSERT INTO schema_migrations(version, name, applied_at) VALUES (?, ?, ?)", (version, name, now_iso()))
            except Exception as error:
                if not conn.in_transaction:  # SQLite already abandoned everything (for example a full disk)
                    raise
                conn.execute("ROLLBACK TO migration")
                failure = error
                break
            conn.execute("RELEASE migration")
            applied.append(version)
    if failure is not None:
        raise failure
    return applied


def rollback(path: Path, to_version: int, policy: Optional[backups.BackupPolicy] = None) -> list[int]:
    """EXPLICIT, manual: drop the tables of migrations above `to_version` (newest first). Backs up first. Never called automatically."""
    path = Path(path)
    if not any(to_version < m[0] <= current_version(path) for m in MIGRATIONS):
        return []
    done: list[int] = []
    with _schema_change(path) as conn:
        have = _version(conn)
        undo = sorted((m for m in MIGRATIONS if to_version < m[0] <= have), key=lambda m: -m[0])
        if not undo:
            return []
        backup(path, f"pre-rollback-v{have}", policy)
        for version, _name, _up, down in undo:
            for statement in _statements(down):
                conn.execute(statement)
            conn.execute("DELETE FROM schema_migrations WHERE version = ?", (version,))
            done.append(version)
    return done
