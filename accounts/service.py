"""Account services: registration, login, sessions, CSRF, consents, recipients, preferences, export, deletion, admin, legacy claim.

Every user-owned query filters on `user_id`; an object that belongs to someone else is reported as 404, exactly like a missing
one. Nothing here sets cookies or knows about HTTP: the Next.js layer owns the browser cookie and forwards the raw session token.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import unicodedata
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any, Optional

import security

from . import backups, gifting, hooks, occasions, scrub, textnorm
from .config import AccountsConfig
from .db import CONSENT_KINDS, MEMORY_KINDS, TRAITS, connect, iso, migrate, now_iso, parse_iso, utcnow
from .errors import (GENERIC_LOGIN_FAILURE, GENERIC_REGISTER_FAILURE, AccountError, forbidden, not_found, unauthenticated)
from .mailer import Mailer

# Wording shown to the user is NOT final (an open product decision); the version is stored with every consent record.
CONSENT_TEXT_VERSION = "draft-2026-11-29"

_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s.]{2,63}$")
# A real hash to verify against when the e-mail is unknown, so "no such account" and "wrong password" take the same time.
_DUMMY_HASH = security.hash_password("giftbro-timing-equaliser-Not-A-Real-Password-1")


def normalize_email(value: str) -> str:
    v = unicodedata.normalize("NFKC", (value or "")).strip().lower()
    if len(v) > 254 or not _EMAIL.match(v) or any(ord(c) < 32 for c in v):
        raise AccountError(422, "invalid_email", "Enter a valid email address.")
    return v


def _uid() -> str:
    return str(uuid.uuid4())


def _sha256(value: str) -> str:
    """Lookup digest of a 256-bit random session or password-reset token. NEVER used for passwords (those use Argon2id in security.py).

    A fast hash is correct here: the input is secrets.token_urlsafe(32), so there is nothing to guess and a slow, salted hash would add
    no protection, while the deterministic digest is what lets the database find the row (and consume it atomically) from the token."""
    return hashlib.sha256(value.encode()).hexdigest()


class Accounts:
    def __init__(self, cfg: AccountsConfig, secret: str, store: Any = None):
        self.cfg = cfg
        self._secret = secret.encode()
        self.store = store  # optional rate-limit store (ratelimit.MemoryStore) for the register limit
        self.mailer = Mailer(cfg)
        migrate(cfg.db_path, policy=cfg.backups)
        backups.cleanup(cfg.db_path, cfg.backups)

    # --------------------------------------------------------------------------------- keyed hashes (domain separated)
    def _h(self, purpose: str, value: str) -> str:
        return hmac.new(self._secret, f"{purpose}:{value}".encode(), hashlib.sha256).hexdigest()

    def csrf_token(self, token_hash: str) -> str:
        return self._h("csrf", token_hash)

    def check_csrf(self, token_hash: str, presented: Optional[str]) -> bool:
        return bool(presented) and hmac.compare_digest(self.csrf_token(token_hash), presented)

    def _db(self):
        return connect(self.cfg.db_path)

    # --------------------------------------------------------------------------------- audit
    def _audit(self, conn, actor: Optional[str], action: str, object_type: str = "", object_id: str = "", meta: Optional[dict] = None):
        conn.execute("INSERT INTO audit_log(actor_user_id, action, object_type, object_id, at, meta) VALUES (?,?,?,?,?,?)",
                     (actor, action, object_type or None, object_id or None, now_iso(), json.dumps(meta) if meta else None))

    # --------------------------------------------------------------------------------- sessions
    def _new_session(self, conn, user_id: str, ip: str, user_agent: str) -> dict:
        raw = secrets.token_urlsafe(32)
        th = _sha256(raw)
        now = utcnow()
        expires = now + timedelta(days=self.cfg.session_absolute_days)
        conn.execute("INSERT INTO sessions(id, user_id, token_hash, created_at, expires_at, last_seen_at, ip_hash, user_agent) VALUES (?,?,?,?,?,?,?,?)",
                     (_uid(), user_id, th, iso(now), iso(expires), iso(now), self._h("ip", ip or "unknown")[:32], (user_agent or "")[:200]))
        return {"session_token": raw, "csrf_token": self.csrf_token(th), "expires_at": iso(expires),
                "max_age": int((expires - now).total_seconds())}

    def authenticate(self, raw_token: Optional[str]) -> Optional[dict]:
        """The signed-in user for a raw session token, or None. Enforces absolute expiry, idle timeout and disabled accounts."""
        if not raw_token or len(raw_token) > 200:
            return None
        th = _sha256(raw_token)
        with self._db() as conn:
            row = conn.execute(
                "SELECT s.id AS sid, s.expires_at, s.last_seen_at, u.id AS uid, u.email, u.role, u.display_name, u.disabled_at "
                "FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?", (th,)).fetchone()
            if not row:
                return None
            now = utcnow()
            idle_limit = parse_iso(row["last_seen_at"]) + timedelta(hours=self.cfg.session_idle_hours)
            if row["disabled_at"] or parse_iso(row["expires_at"]) <= now or idle_limit <= now:
                conn.execute("DELETE FROM sessions WHERE id = ?", (row["sid"],))
                return None
            if (now - parse_iso(row["last_seen_at"])).total_seconds() > 60:  # throttle writes
                conn.execute("UPDATE sessions SET last_seen_at = ? WHERE id = ?", (iso(now), row["sid"]))
            return {"user_id": row["uid"], "email": row["email"], "role": row["role"], "display_name": row["display_name"],
                    "session_id": row["sid"], "token_hash": th}

    def logout(self, raw_token: Optional[str]) -> None:
        if raw_token:
            with self._db() as conn:
                conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_sha256(raw_token),))

    def purge_expired(self) -> int:
        now = now_iso()
        with self._db() as conn:
            n = conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,)).rowcount
            cutoff = iso(utcnow() - timedelta(days=30))
            conn.execute("DELETE FROM login_attempts WHERE at < ?", (cutoff,))
            conn.execute("DELETE FROM password_resets WHERE expires_at < ? OR used_at IS NOT NULL AND used_at < ?", (iso(utcnow() - timedelta(days=1)), iso(utcnow() - timedelta(days=1))))
            return n

    # --------------------------------------------------------------------------------- lockout
    def _lock_status(self, conn, email_hash: str, ip_hash: str, ip_known: bool = True) -> Optional[int]:
        """Seconds until the oldest counted failure leaves the window if ANY scope is over its limit, else None.

        `ip_known` is False when the address is shared (loopback, or every visitor arrives through our own server): the two
        per-address scopes are then skipped, because their counters would cover everyone. The per-account scope always applies."""
        window = timedelta(minutes=self.cfg.login_window_minutes)
        since = iso(utcnow() - window)
        scopes = [("email_hash = ?", (email_hash,), self.cfg.login_fail_per_account)]
        if ip_known:
            scopes += [("email_hash = ? AND ip_hash = ?", (email_hash, ip_hash), self.cfg.login_fail_per_account_ip),
                       ("ip_hash = ?", (ip_hash,), self.cfg.login_fail_per_ip)]
        worst = None
        for where, args, limit in scopes:
            rows = conn.execute(f"SELECT at FROM login_attempts WHERE succeeded = 0 AND at >= ? AND {where} ORDER BY at ASC", (since, *args)).fetchall()
            if len(rows) >= limit:
                # the lock lifts when enough old failures have aged out to drop below the limit
                release_at = parse_iso(rows[len(rows) - limit]["at"]) + window
                wait = max(1, int((release_at - utcnow()).total_seconds()) + 1)
                worst = wait if worst is None else max(worst, wait)
        return worst

    def _locked_error(self, wait: int) -> AccountError:
        return AccountError(429, "login_locked", "Too many attempts. Please wait before trying again.", retry_after=wait)

    def _record(self, conn, email_hash: str, ip_hash: str, ok: bool):
        if ok:
            conn.execute("DELETE FROM login_attempts WHERE succeeded = 0 AND email_hash = ? AND ip_hash = ?", (email_hash, ip_hash))
        conn.execute("INSERT INTO login_attempts(email_hash, ip_hash, succeeded, at) VALUES (?,?,?,?)", (email_hash, ip_hash, 1 if ok else 0, now_iso()))

    def _reserve_attempt(self, conn, email_hash: str, ip_hash: str, ip_known: bool):
        """Refuse a locked account, otherwise count this attempt as a failure BEFORE the password is checked, all under the write lock.
        Checking first and recording afterwards would let any number of simultaneous guesses pass the same check. A correct password
        then clears the reservation (`_record` with ok=True)."""
        conn.execute("BEGIN IMMEDIATE")
        wait = self._lock_status(conn, email_hash, ip_hash, ip_known)
        if wait:
            raise self._locked_error(wait)
        self._record(conn, email_hash, ip_hash, False)

    # --------------------------------------------------------------------------------- registration / login
    def _check_register_limit(self, ip: str):
        if self.store is None:
            return
        from ratelimit import Quota  # local import: the limiter is optional for unit use
        out = self.store.try_consume([Quota(f"register:{self._h('ip', ip or 'unknown')[:16]}", self.cfg.register_per_hour_per_ip, 3600)])
        if not out.allowed:
            raise AccountError(429, "rate_limited", "Too many sign-ups from this network. Please try again later.", retry_after=max(1, int(out.retry_after)))

    def register(self, email: str, password: str, display_name: Optional[str], ip: str, user_agent: str, *, role: str = "user", force: bool = False, ip_known: bool = True) -> dict:
        if not self.cfg.registration_enabled and not force:
            raise AccountError(403, "registration_closed", "New accounts are not being created right now.")
        if not force and ip_known:  # the per-address sign-up cap is deferred for shared addresses
            self._check_register_limit(ip)
        email_n = normalize_email(email)
        problem = security.password_policy_error(password or "")
        if problem:
            raise AccountError(422, "weak_password", problem)
        local = email_n.split("@")[0]
        if len(local) >= 4 and local in (password or "").lower():
            raise AccountError(422, "weak_password", "The password must not contain your email name.")
        name = security.clean_text(display_name or "", 60) or None
        uid = _uid()
        pw_hash = security.hash_password(password)
        try:
            with self._db() as conn:
                conn.execute("INSERT INTO users(id, email, password_hash, role, display_name, created_at, password_changed_at) VALUES (?,?,?,?,?,?,?)",
                             (uid, email_n, pw_hash, role, name, now_iso(), now_iso()))
                self._audit(conn, uid, "register", "user", uid)
                sess = self._new_session(conn, uid, ip, user_agent)
        except sqlite3.IntegrityError:
            raise AccountError(409, "cannot_register", GENERIC_REGISTER_FAILURE) from None
        return {"user": self._public_user(uid), **sess}

    def login(self, email: str, password: str, ip: str, user_agent: str, *, ip_known: bool = True) -> dict:
        try:
            email_n = normalize_email(email)
        except AccountError:
            raise AccountError(401, "invalid_credentials", GENERIC_LOGIN_FAILURE) from None
        eh, iph = self._h("email", email_n), self._h("ip", ip or "unknown")[:32]
        with self._db() as conn:
            self._reserve_attempt(conn, eh, iph, ip_known)
        with self._db() as conn:
            row = conn.execute("SELECT id, password_hash, disabled_at FROM users WHERE email = ?", (email_n,)).fetchone()
        ok = security.verify_password(row["password_hash"] if row else _DUMMY_HASH, password or "")  # no database lock held meanwhile
        if not (row and ok) or row["disabled_at"]:
            raise AccountError(401, "invalid_credentials", GENERIC_LOGIN_FAILURE)
        with self._db() as conn:
            self._record(conn, eh, iph, True)
            conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (now_iso(), row["id"]))
            sess = self._new_session(conn, row["id"], ip, user_agent)  # a fresh session on every login (no fixation)
            self._audit(conn, row["id"], "login", "user", row["id"])
        return {"user": self._public_user(row["id"]), **sess}

    def _reauth(self, user_id: str, password: str, ip: str, ip_known: bool = True):
        """Confirm the password for a sensitive action. Wrong guesses count toward the same lockout as login. Call it BEFORE opening the
        transaction of the action itself."""
        with self._db() as conn:
            u = conn.execute("SELECT email, password_hash FROM users WHERE id = ?", (user_id,)).fetchone()
        if not u:
            raise unauthenticated()
        eh, iph = self._h("email", u["email"]), self._h("ip", ip or "unknown")[:32]
        with self._db() as conn:
            self._reserve_attempt(conn, eh, iph, ip_known)
        if not security.verify_password(u["password_hash"], password or ""):
            raise AccountError(403, "reauth_failed", "That password is not correct.")
        with self._db() as conn:
            self._record(conn, eh, iph, True)

    def change_password(self, user_id: str, current: str, new: str, ip: str, keep_session_id: Optional[str], ip_known: bool = True) -> None:
        problem = security.password_policy_error(new or "")
        if problem:
            raise AccountError(422, "weak_password", problem)
        self._reauth(user_id, current, ip, ip_known)
        with self._db() as conn:
            if current == new:
                raise AccountError(422, "weak_password", "Choose a password you haven't just used.")
            conn.execute("UPDATE users SET password_hash = ?, password_changed_at = ? WHERE id = ?", (security.hash_password(new), now_iso(), user_id))
            conn.execute("DELETE FROM sessions WHERE user_id = ? AND id != ?", (user_id, keep_session_id or ""))  # sign out everywhere else
            conn.execute("UPDATE password_resets SET used_at = ? WHERE user_id = ? AND used_at IS NULL", (now_iso(), user_id))  # cancel pending reset links
            self._audit(conn, user_id, "password_changed", "user", user_id)


    # --------------------------------------------------------------------------------- password reset (single-use, expiring tokens)
    def reset_available(self) -> bool:
        return self.cfg.email_configured

    def _reset_ip_limit(self, ip: str, kind: str, limit: int):
        if self.store is None:
            return
        from ratelimit import Quota
        out = self.store.try_consume([Quota(f"{kind}:{self._h('ip', ip or 'unknown')[:16]}", limit, 3600)])
        if not out.allowed:
            raise AccountError(429, "rate_limited", "Too many attempts from this network. Please try again later.", retry_after=max(1, int(out.retry_after)))

    def request_password_reset(self, email: str, ip: str, ip_known: bool = True) -> Optional[tuple[str, str]]:
        """Create a reset token for an existing, enabled account and return (address, raw token) so the caller can e-mail it.

        Returns None whenever nothing should be sent (unknown or disabled account, too many requests for that account, invalid address) and
        the caller answers EVERY such request identically, so the response never reveals whether an address has an account. The raw
        token exists only in the returned value and in the e-mail: the database stores its SHA-256 only, and nothing here logs it."""
        if not self.cfg.email_configured:
            raise AccountError(503, "email_not_configured", "Password reset by e-mail is not available on this server.")
        if ip_known:
            self._reset_ip_limit(ip, "resetreq", self.cfg.reset_per_ip_per_hour)
        try:
            email_n = normalize_email(email)
        except AccountError:
            return None
        raw = secrets.token_urlsafe(32)  # 256 bits from the operating system's CSPRNG
        now = utcnow()
        with self._db() as conn:
            u = conn.execute("SELECT id, disabled_at FROM users WHERE email = ?", (email_n,)).fetchone()
            if not u or u["disabled_at"]:
                return None
            recent = conn.execute("SELECT COUNT(*) FROM password_resets WHERE user_id = ? AND created_at >= ?", (u["id"], iso(now - timedelta(hours=1)))).fetchone()[0]
            if recent >= self.cfg.reset_per_email_per_hour:
                return None  # silently: telling the requester would reveal that the account exists
            conn.execute("UPDATE password_resets SET used_at = ? WHERE user_id = ? AND used_at IS NULL", (iso(now), u["id"]))  # one live link at a time
            conn.execute("INSERT INTO password_resets(id, user_id, token_hash, created_at, expires_at) VALUES (?,?,?,?,?)",
                         (_uid(), u["id"], _sha256(raw), iso(now), iso(now + timedelta(minutes=self.cfg.reset_token_minutes))))
            self._audit(conn, u["id"], "password_reset_requested", "user", u["id"])
        return email_n, raw

    def confirm_password_reset(self, token: str, new_password: str, ip: str, ip_known: bool = True) -> None:
        """Set a new password with a reset token. The token is consumed atomically: exactly one caller can ever use it."""
        problem = security.password_policy_error(new_password or "")
        if problem:
            raise AccountError(422, "weak_password", problem)  # checked BEFORE the token, so a typo does not burn the link
        if ip_known:
            self._reset_ip_limit(ip, "resetconf", max(self.cfg.reset_per_ip_per_hour, 30))
        invalid = AccountError(400, "invalid_reset_token", "This reset link is not valid any more. Request a new one.")
        if not token or len(token) > 200:
            raise invalid
        th = _sha256(token)
        now = now_iso()
        with self._db() as conn:
            row = conn.execute("SELECT id, user_id, expires_at, used_at FROM password_resets WHERE token_hash = ?", (th,)).fetchone()
            if not row or row["used_at"] or row["expires_at"] <= now:
                raise invalid  # unknown, already used and expired are indistinguishable to the caller
            claimed = conn.execute("UPDATE password_resets SET used_at = ? WHERE id = ? AND used_at IS NULL", (now, row["id"])).rowcount
            if claimed != 1:
                raise invalid  # lost a race with another request using the same token
            uid = row["user_id"]
            u = conn.execute("SELECT email, disabled_at FROM users WHERE id = ?", (uid,)).fetchone()
            if not u or u["disabled_at"]:
                raise invalid
            conn.execute("UPDATE users SET password_hash = ?, password_changed_at = ? WHERE id = ?", (security.hash_password(new_password), now, uid))
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (uid,))  # whoever was signed in (possibly an intruder) is signed out everywhere
            conn.execute("UPDATE password_resets SET used_at = ? WHERE user_id = ? AND used_at IS NULL", (now, uid))  # cancel any other live link
            conn.execute("DELETE FROM login_attempts WHERE succeeded = 0 AND email_hash = ?", (self._h("email", u["email"]),))  # the owner proved control: lift lockouts
            self._audit(conn, uid, "password_reset_completed", "user", uid)

    # --------------------------------------------------------------------------------- users
    def _public_user(self, user_id: str) -> dict:
        with self._db() as conn:
            r = conn.execute("SELECT id, email, role, display_name, created_at, locale FROM users WHERE id = ?", (user_id,)).fetchone()
        return {"id": r["id"], "email": r["email"], "role": r["role"], "display_name": r["display_name"], "created_at": r["created_at"], "locale": r["locale"]}

    def me(self, ctx: dict) -> dict:
        return {"user": self._public_user(ctx["user_id"]), "csrf_token": self.csrf_token(ctx["token_hash"])}

    def update_profile(self, user_id: str, display_name: Optional[str], locale: Optional[str]) -> dict:
        with self._db() as conn:
            if display_name is not None:
                conn.execute("UPDATE users SET display_name = ? WHERE id = ?", (security.clean_text(display_name, 60) or None, user_id))
            if locale is not None:
                conn.execute("UPDATE users SET locale = ? WHERE id = ?", (security.clean_text(locale, 12) or None, user_id))
        return self._public_user(user_id)

    # --------------------------------------------------------------------------------- consents
    def get_consents(self, user_id: str) -> list[dict]:
        with self._db() as conn:
            rows = {r["kind"]: r for r in conn.execute("SELECT * FROM consents WHERE user_id = ?", (user_id,)).fetchall()}
        out = []
        for kind in CONSENT_KINDS:
            r = rows.get(kind)
            out.append({"kind": kind, "granted": bool(r and r["granted"]), "granted_at": r["granted_at"] if r else None,
                        "withdrawn_at": r["withdrawn_at"] if r else None, "text_version": r["text_version"] if r else CONSENT_TEXT_VERSION})
        return out

    def set_consent(self, user_id: str, kind: str, granted: bool) -> list[dict]:
        if kind not in CONSENT_KINDS:
            raise AccountError(422, "invalid_consent", "Unknown consent type.")
        now = now_iso()
        with self._db() as conn:
            if granted:
                conn.execute("INSERT INTO consents(user_id, kind, granted, granted_at, text_version) VALUES (?,?,1,?,?) "
                             "ON CONFLICT(user_id, kind) DO UPDATE SET granted = 1, granted_at = excluded.granted_at, withdrawn_at = NULL, text_version = excluded.text_version",
                             (user_id, kind, now, CONSENT_TEXT_VERSION))
            else:
                conn.execute("INSERT INTO consents(user_id, kind, granted, withdrawn_at, text_version) VALUES (?,?,0,?,?) "
                             "ON CONFLICT(user_id, kind) DO UPDATE SET granted = 0, withdrawn_at = excluded.withdrawn_at, text_version = excluded.text_version",
                             (user_id, kind, now, CONSENT_TEXT_VERSION))
                if kind == "memory":  # withdrawing consent erases what it allowed, including copies inside saved items
                    for r in conn.execute("SELECT id, name FROM recipients WHERE user_id = ?", (user_id,)).fetchall():
                        self._scrub_memories(conn, user_id, r["id"], r["name"], wording=True)
                    conn.execute("DELETE FROM recipient_memories WHERE user_id = ?", (user_id,))
                    conn.execute("UPDATE recipients SET memory_enabled = 0 WHERE user_id = ?", (user_id,))
            self._audit(conn, user_id, "consent_granted" if granted else "consent_withdrawn", "consent", kind)
        if kind == "memory" and not granted:
            hooks.erased(user_id, memory_only=True)  # conversations that used the memory it allowed are forgotten too
        return self.get_consents(user_id)

    def _has_consent(self, conn, user_id: str, kind: str) -> bool:
        r = conn.execute("SELECT granted FROM consents WHERE user_id = ? AND kind = ?", (user_id, kind)).fetchone()
        return bool(r and r["granted"])

    # --------------------------------------------------------------------------------- preferences
    def get_preferences(self, user_id: str) -> dict:
        with self._db() as conn:
            r = conn.execute("SELECT data, updated_at FROM user_preferences WHERE user_id = ?", (user_id,)).fetchone()
        return {"preferences": json.loads(r["data"]) if r else {}, "updated_at": r["updated_at"] if r else None}

    def put_preferences(self, user_id: str, data: dict) -> dict:
        with self._db() as conn:
            conn.execute("INSERT INTO user_preferences(user_id, data, updated_at) VALUES (?,?,?) "
                         "ON CONFLICT(user_id) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at", (user_id, json.dumps(data, sort_keys=True), now_iso()))
        return self.get_preferences(user_id)

    # --------------------------------------------------------------------------------- recipients
    def _recipient_row(self, conn, user_id: str, rid: str):
        r = conn.execute("SELECT * FROM recipients WHERE id = ? AND user_id = ?", (rid, user_id)).fetchone()
        if not r:
            raise not_found()
        return r

    def _recipient_dict(self, conn, r, with_memories: bool = False) -> dict:
        traits = {t["trait"]: t["score"] for t in conn.execute("SELECT trait, score FROM recipient_traits WHERE recipient_id = ? ORDER BY trait", (r["id"],))}
        out = {"id": r["id"], "name": r["name"], "relationship": r["relationship"], "birthday_month_day": r["birthday_month_day"],
               "age_band": r["age_band"], "memory_enabled": bool(r["memory_enabled"]), "traits": traits,
               "created_at": r["created_at"], "updated_at": r["updated_at"]}
        if with_memories:
            out["memories"] = [self._memory_dict(m) for m in conn.execute("SELECT * FROM recipient_memories WHERE recipient_id = ? ORDER BY created_at, id", (r["id"],))]
        return out

    @staticmethod
    def _memory_dict(m) -> dict:
        return {"id": m["id"], "kind": m["kind"], "text": m["text"], "created_at": m["created_at"], "updated_at": m["updated_at"]}

    def _set_traits(self, conn, rid: str, traits: dict[str, float]):
        conn.execute("DELETE FROM recipient_traits WHERE recipient_id = ?", (rid,))
        for t, s in traits.items():
            if t not in TRAITS:
                raise AccountError(422, "invalid_trait", "Unknown trait.")
            conn.execute("INSERT INTO recipient_traits(recipient_id, trait, score, source) VALUES (?,?,?, 'user')", (rid, t, float(s)))

    def create_recipient(self, user_id: str, d: dict) -> dict:
        with self._db() as conn:
            if conn.execute("SELECT COUNT(*) FROM recipients WHERE user_id = ?", (user_id,)).fetchone()[0] >= self.cfg.max_recipients:
                raise AccountError(409, "limit_reached", "You've reached the maximum number of recipients.")
            if d.get("memory_enabled") and not self._has_consent(conn, user_id, "memory"):
                raise AccountError(409, "consent_required", "Turn on the memory consent first.")
            rid, now = _uid(), now_iso()
            conn.execute("INSERT INTO recipients(id, user_id, name, relationship, birthday_month_day, age_band, memory_enabled, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                         (rid, user_id, d["name"], d.get("relationship"), d.get("birthday_month_day"), d.get("age_band"), 1 if d.get("memory_enabled") else 0, now, now))
            self._set_traits(conn, rid, d.get("traits") or {})
            self._audit(conn, user_id, "recipient_created", "recipient", rid)
            return self._recipient_dict(conn, self._recipient_row(conn, user_id, rid))

    def list_recipients(self, user_id: str) -> list[dict]:
        with self._db() as conn:
            return [self._recipient_dict(conn, r) for r in conn.execute("SELECT * FROM recipients WHERE user_id = ? ORDER BY name COLLATE NOCASE, id", (user_id,))]

    def get_recipient(self, user_id: str, rid: str) -> dict:
        with self._db() as conn:
            return self._recipient_dict(conn, self._recipient_row(conn, user_id, rid), with_memories=True)

    def update_recipient(self, user_id: str, rid: str, d: dict) -> dict:
        d = {k: v for k, v in d.items() if not (v is None and k in ("name", "memory_enabled"))}  # null means "leave it": never erase by accident
        with self._db() as conn:
            r = self._recipient_row(conn, user_id, rid)
            if d.get("memory_enabled") and not self._has_consent(conn, user_id, "memory"):
                raise AccountError(409, "consent_required", "Turn on the memory consent first.")
            fields = {k: d[k] for k in ("name", "relationship", "birthday_month_day", "age_band") if k in d}
            if "memory_enabled" in d:
                fields["memory_enabled"] = 1 if d["memory_enabled"] else 0
                if not d["memory_enabled"]:
                    self._scrub_memories(conn, user_id, rid, r["name"], wording=True)
                    conn.execute("DELETE FROM recipient_memories WHERE recipient_id = ?", (rid,))  # turning memory off erases it
            if fields:
                sets = ", ".join(f"{k} = ?" for k in fields)
                conn.execute(f"UPDATE recipients SET {sets}, updated_at = ? WHERE id = ? AND user_id = ?", (*fields.values(), now_iso(), rid, user_id))
            if "traits" in d and d["traits"] is not None:
                self._set_traits(conn, rid, d["traits"])
                conn.execute("UPDATE recipients SET updated_at = ? WHERE id = ?", (now_iso(), rid))
            self._audit(conn, user_id, "recipient_updated", "recipient", rid)
            out = self._recipient_dict(conn, self._recipient_row(conn, user_id, rid), with_memories=True)
        if "memory_enabled" in d and not d["memory_enabled"]:
            hooks.erased(user_id, rid, memory_only=True)  # memory switched off: conversations that used it are forgotten
        return out

    def _scrub_memories(self, conn, user_id: str, rid: str, name: str, *, wording: bool, only: Optional[list] = None) -> int:
        """Remove copies of this recipient's memories (all of them, or `only` these texts) from saved items. Same transaction as the change."""
        texts = only if only is not None else [m["text"] for m in conn.execute(
            "SELECT text FROM recipient_memories WHERE recipient_id = ? AND user_id = ?", (rid, user_id))]
        return scrub.scrub(conn, user_id, rid, name, texts, wording=wording)

    def _recipient_links(self, conn, user_id: str, rid: str) -> dict:
        """Every record deleting this recipient removes, by type."""
        count = lambda sql: conn.execute(sql, (rid, user_id)).fetchone()[0]  # noqa: E731
        return {
            "profile": 1,
            "traits": conn.execute("SELECT COUNT(*) FROM recipient_traits WHERE recipient_id = ?", (rid,)).fetchone()[0],
            "memories": count("SELECT COUNT(*) FROM recipient_memories WHERE recipient_id = ? AND user_id = ?"),
            "gift_history": count("SELECT COUNT(*) FROM gift_history WHERE recipient_id = ? AND user_id = ?"),
            "occasions": count("SELECT COUNT(*) FROM occasions WHERE recipient_id = ? AND user_id = ?"),
            "wishlist_items": count("SELECT COUNT(*) FROM wishlist_items WHERE recipient_id = ? AND user_id = ?"),
            "bundles": count("SELECT COUNT(*) FROM bundles WHERE recipient_id = ? AND user_id = ?"),
        }

    def deletion_preview(self, user_id: str, rid: str) -> dict:
        """What deleting this recipient would remove, so the person can see it before confirming. Read-only."""
        with self._db() as conn:
            r = self._recipient_row(conn, user_id, rid)
            counts = self._recipient_links(conn, user_id, rid)
        return {"recipient_id": rid, "name": r["name"], "counts": counts, "total": sum(counts.values()),
                "backup_retention_days": self.cfg.backups.retention_days}

    def delete_recipient(self, user_id: str, rid: str, expected_total: Optional[int] = None) -> dict:
        """Delete a recipient and every record linked to them: profile, traits, memories, gift history, occasions (and what was done with their
        reminders), wishlist items and bundles. Records of other recipients are kept, but lose copies of this person's memories and any
        reference to what was deleted. `expected_total` (from the preview) makes the delete refuse if the records changed in between."""
        with self._db() as conn:
            r = self._recipient_row(conn, user_id, rid)
            counts = self._recipient_links(conn, user_id, rid)
            if expected_total is not None and expected_total != sum(counts.values()):
                raise AccountError(409, "records_changed", "The records linked to this recipient changed. Check the list again before deleting.")
            gone_wishes = {w["id"] for w in conn.execute("SELECT id FROM wishlist_items WHERE recipient_id = ? AND user_id = ?", (rid, user_id))}
            gone_bundles = [b["id"] for b in conn.execute("SELECT id FROM bundles WHERE recipient_id = ? AND user_id = ?", (rid, user_id))]
            memories = [m["text"] for m in conn.execute("SELECT text FROM recipient_memories WHERE recipient_id = ? AND user_id = ?", (rid, user_id))]
            for table in ("wishlist_items", "bundles", "gift_history", "occasions"):  # occasion_states cascade from occasions
                conn.execute(f"DELETE FROM {table} WHERE recipient_id = ? AND user_id = ?", (rid, user_id))
            self._scrub_memories(conn, user_id, rid, r["name"], wording=False, only=memories)  # copies inside what remains
            self._forget_references(conn, user_id, rid, gone_wishes)
            conn.execute("DELETE FROM recipients WHERE id = ? AND user_id = ?", (rid, user_id))  # traits and memories cascade
            for oid in (rid, *gone_wishes, *gone_bundles):
                conn.execute("DELETE FROM audit_log WHERE actor_user_id = ? AND object_id = ?", (user_id, oid))
            self._audit(conn, user_id, "recipient_deleted", "recipient", self._h("rid", rid)[:16])  # a keyed digest, not a reference
        hooks.erased(user_id, rid)
        return counts

    def _forget_references(self, conn, user_id: str, rid: str, gone_wishes: set) -> None:
        """No record may keep pointing at a deleted recipient or at a wishlist item deleted with them (including ids held inside JSON)."""
        for row in conn.execute("SELECT id, payload FROM wishlist_items WHERE user_id = ? AND payload IS NOT NULL", (user_id,)).fetchall():
            payload = json.loads(row["payload"])
            if isinstance(payload, dict) and payload.get("origin") == rid:
                del payload["origin"]
                conn.execute("UPDATE wishlist_items SET payload = ? WHERE id = ?", (json.dumps(payload, sort_keys=True, separators=(",", ":")), row["id"]))
        for row in conn.execute("SELECT id, items FROM bundles WHERE user_id = ?", (user_id,)).fetchall():
            items, dirty = json.loads(row["items"]), False
            for it in items:
                if it.get("origin") == rid:
                    del it["origin"]
                    dirty = True
                if it.get("wishlist_item_id") in gone_wishes:
                    it["wishlist_item_id"], dirty = None, True
            if dirty:
                conn.execute("UPDATE bundles SET items = ? WHERE id = ?", (json.dumps(items, sort_keys=True), row["id"]))

    # --- memories (only with BOTH the account-level consent and the per-recipient switch)
    def _memory_gate(self, conn, user_id: str, rid: str):
        r = self._recipient_row(conn, user_id, rid)
        if not self._has_consent(conn, user_id, "memory") or not r["memory_enabled"]:
            raise AccountError(409, "memory_disabled", "Memory is off. Turn on the memory consent and enable it for this recipient.")
        return r

    LEARNABLE_KINDS = ("likes", "dislikes", "style", "owns")  # what a conversation may teach: never "allergy" or "note"

    def add_memory(self, user_id: str, rid: str, kind: str, text: str, source_conversation_id: Optional[str] = None, *,
                   learned: bool = False) -> dict:
        """Save one memory. `learned=True` is the path used when a person APPROVES a preference proposed from a conversation. It adds
        checks the dashboard form does not need: only the learnable kinds, no health or allergy information, and never a duplicate
        or a contradiction of something already saved (an existing memory is never edited, replaced or deleted by this path)."""
        if kind not in MEMORY_KINDS:
            raise AccountError(422, "invalid_memory", "Unknown memory type.")
        if learned:
            if kind not in self.LEARNABLE_KINDS:
                raise AccountError(422, "invalid_memory", "That kind of detail can't be saved from a conversation. Add it in your dashboard instead.")
            if textnorm.is_sensitive(text):
                raise AccountError(422, "sensitive", "Health and allergy details are never saved from a conversation. You can add them in your dashboard yourself.")
        with self._db() as conn:
            self._memory_gate(conn, user_id, rid)
            if conn.execute("SELECT COUNT(*) FROM recipient_memories WHERE recipient_id = ?", (rid,)).fetchone()[0] >= self.cfg.max_memories_per_recipient:
                raise AccountError(409, "limit_reached", "This recipient has the maximum number of memories.")
            if learned:
                mine = set(textnorm.pieces(text))
                for m in conn.execute("SELECT kind, text FROM recipient_memories WHERE recipient_id = ? AND user_id = ?", (rid, user_id)):
                    have = set(textnorm.pieces(m["text"]))
                    if m["kind"] == kind and mine <= have:
                        raise AccountError(409, "duplicate", "That is already saved.")
                    opposite = {"likes": "dislikes", "dislikes": "likes"}.get(kind)
                    if opposite and m["kind"] == opposite and mine & have:
                        raise AccountError(409, "conflict", "That contradicts something already saved. Change or remove the saved detail in your dashboard first.")
            mid, now = _uid(), now_iso()
            conn.execute("INSERT INTO recipient_memories(id, recipient_id, user_id, kind, text, source_conversation_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                         (mid, rid, user_id, kind, text, source_conversation_id, now, now))
            if learned:
                self._audit(conn, user_id, "recipient_memory_learned", "recipient", rid)  # an action, never the content
            return self._memory_dict(conn.execute("SELECT * FROM recipient_memories WHERE id = ?", (mid,)).fetchone())

    def list_memories(self, user_id: str, rid: str) -> list[dict]:
        with self._db() as conn:
            self._recipient_row(conn, user_id, rid)  # 404 for someone else's recipient
            return [self._memory_dict(m) for m in conn.execute("SELECT * FROM recipient_memories WHERE recipient_id = ? AND user_id = ? ORDER BY created_at, id", (rid, user_id))]

    def update_memory(self, user_id: str, rid: str, mid: str, kind: Optional[str], text: Optional[str]) -> dict:
        with self._db() as conn:
            self._memory_gate(conn, user_id, rid)
            m = conn.execute("SELECT * FROM recipient_memories WHERE id = ? AND recipient_id = ? AND user_id = ?", (mid, rid, user_id)).fetchone()
            if not m:
                raise not_found()
            if kind is not None and kind not in MEMORY_KINDS:
                raise AccountError(422, "invalid_memory", "Unknown memory type.")
            if text is not None and text != m["text"]:  # the old wording must not survive in saved explanations
                self._scrub_memories(conn, user_id, rid, self._recipient_row(conn, user_id, rid)["name"], wording=False, only=[m["text"]])
            conn.execute("UPDATE recipient_memories SET kind = ?, text = ?, updated_at = ? WHERE id = ?", (kind or m["kind"], text if text is not None else m["text"], now_iso(), mid))
            return self._memory_dict(conn.execute("SELECT * FROM recipient_memories WHERE id = ?", (mid,)).fetchone())

    def delete_memory(self, user_id: str, rid: str, mid: str) -> None:
        with self._db() as conn:
            r = self._recipient_row(conn, user_id, rid)
            m = conn.execute("SELECT text FROM recipient_memories WHERE id = ? AND recipient_id = ? AND user_id = ?", (mid, rid, user_id)).fetchone()
            if not m:
                raise not_found()
            self._scrub_memories(conn, user_id, rid, r["name"], wording=False, only=[m["text"]])
            conn.execute("DELETE FROM recipient_memories WHERE id = ? AND recipient_id = ? AND user_id = ?", (mid, rid, user_id))

    def clear_memories(self, user_id: str, rid: str) -> int:
        with self._db() as conn:
            r = self._recipient_row(conn, user_id, rid)
            self._scrub_memories(conn, user_id, rid, r["name"], wording=True)
            return conn.execute("DELETE FROM recipient_memories WHERE recipient_id = ? AND user_id = ?", (rid, user_id)).rowcount

    # --------------------------------------------------------------------------------- gift discovery
    # The ONLY door through which gift discovery reads a saved recipient. It exposes a fixed, small set of fields and nothing else:
    # no e-mail, no birthday, no age band, no free-text "note" memories, no timestamps and no ids other than the recipient's own.
    DISCOVERY_MEMORY_KINDS = ("likes", "dislikes", "allergy", "owns", "style")  # "note" is unrelated personal text: never used

    def discovery_profile(self, user_id: str, rid: str, *, record_use: bool = False) -> dict:
        """What a gifting conversation may use about one of THIS user's recipients (404 for anyone else's, exactly like a missing one).

        Memories are returned ONLY when BOTH the account-level `memory` consent and this recipient's own memory switch are on; this is
        checked here on every call, never assumed from an earlier answer. `record_use` writes an audit entry (an action, never content).
        """
        with self._db() as conn:
            r = self._recipient_row(conn, user_id, rid)
            consent = self._has_consent(conn, user_id, "memory")
            enabled = bool(r["memory_enabled"])
            use_memory = consent and enabled
            traits = [{"trait": t["trait"], "score": t["score"], "source": t["source"]}
                      for t in conn.execute("SELECT trait, score, source FROM recipient_traits WHERE recipient_id = ? ORDER BY trait", (rid,))]
            memories: list[dict] = []
            if use_memory:
                memories = [{"kind": m["kind"], "text": m["text"]} for m in conn.execute(
                    f"SELECT kind, text FROM recipient_memories WHERE recipient_id = ? AND user_id = ? AND kind IN ({','.join('?' * len(self.DISCOVERY_MEMORY_KINDS))}) "
                    "ORDER BY created_at, id", (rid, user_id, *self.DISCOVERY_MEMORY_KINDS))]
            if record_use:
                self._audit(conn, user_id, "recipient_used_in_discovery", "recipient", rid)
        return {"id": r["id"], "name": r["name"], "relationship": r["relationship"], "traits": traits, "memories": memories,
                "memory": {"consent": consent, "recipient_enabled": enabled, "used": use_memory}}

    # --------------------------------------------------------------------------------- dashboard
    def dashboard(self, ctx: dict) -> dict:
        uid = ctx["user_id"]
        recipients = self.list_recipients(uid)
        with self._db() as conn:
            claim = conn.execute("SELECT 1 FROM legacy_claims").fetchone()
            owns = conn.execute("SELECT 1 FROM legacy_claims WHERE user_id = ?", (uid,)).fetchone()
        return {
            "user": self._public_user(uid),
            "counts": {"recipients": len(recipients), "memories_enabled_recipients": sum(1 for r in recipients if r["memory_enabled"])},
            "recipients": [{k: r[k] for k in ("id", "name", "relationship", "birthday_month_day", "age_band", "memory_enabled")} | {"trait_count": len(r["traits"])} for r in recipients],
            "preferences": self.get_preferences(uid)["preferences"],
            "consents": self.get_consents(uid),
            # Not built yet (roadmap Phase 6); present so the client contract is stable and honest about what is empty.
            "occasions": [], "wishlists": [], "recent_conversations": [],
            "legacy": {"claim_available": self.cfg.legacy_claim_enabled and not claim, "owns_legacy_data": bool(owns)},
        }

    # --------------------------------------------------------------------------------- export / deletion
    def export(self, user_id: str) -> dict:
        with self._db() as conn:
            recipients = [self._recipient_dict(conn, r, with_memories=True) for r in conn.execute("SELECT * FROM recipients WHERE user_id = ? ORDER BY created_at, id", (user_id,))]
            hist = [dict(r) for r in conn.execute("SELECT * FROM owned_legacy_history WHERE user_id = ?", (user_id,))]
            favs = [dict(r) for r in conn.execute("SELECT * FROM owned_legacy_favorites WHERE user_id = ?", (user_id,))]
            audit = [{"action": a["action"], "object_type": a["object_type"], "at": a["at"]} for a in conn.execute("SELECT action, object_type, at FROM audit_log WHERE actor_user_id = ? ORDER BY id", (user_id,))]
            sessions = [{"created_at": s["created_at"], "last_seen_at": s["last_seen_at"], "expires_at": s["expires_at"]} for s in conn.execute("SELECT created_at, last_seen_at, expires_at FROM sessions WHERE user_id = ?", (user_id,))]
        return {"exported_at": now_iso(), "format_version": 1, "user": self._public_user(user_id), "preferences": self.get_preferences(user_id)["preferences"],
                "consents": self.get_consents(user_id), "recipients": recipients, "legacy_history": hist, "legacy_favorites": favs,
                "sessions": sessions, "activity": audit, **gifting.export_all(self, user_id), **occasions.export_all(self, user_id, occasions.resolve_today(None))}

    def delete_account(self, user_id: str, password: str, ip: str, ip_known: bool = True) -> None:
        """Hard delete across every table (foreign keys cascade), after re-authentication. Leaves one minimal, non-personal audit entry."""
        self._reauth(user_id, password, ip, ip_known)
        with self._db() as conn:
            email = conn.execute("SELECT email FROM users WHERE id = ?", (user_id,)).fetchone()["email"]
            conn.execute("DELETE FROM login_attempts WHERE email_hash = ?", (self._h("email", email),))
            conn.execute("DELETE FROM audit_log WHERE actor_user_id = ? OR (object_type = 'user' AND object_id = ?)", (user_id, user_id))
            conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
            self._audit(conn, None, "account_deleted", "user", self._h("uid", user_id)[:16])  # a keyed digest: not reversible to the account
        hooks.erased(user_id)  # every conversation built from this account's saved profiles is forgotten as well

    # --------------------------------------------------------------------------------- admin
    def require_admin(self, ctx: dict) -> None:
        if ctx.get("role") != "admin":
            raise forbidden()

    def admin_list_users(self, limit: int, offset: int) -> dict:
        with self._db() as conn:
            total = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            rows = conn.execute("SELECT id, email, role, display_name, created_at, last_login_at, disabled_at FROM users ORDER BY created_at, id LIMIT ? OFFSET ?", (limit, offset)).fetchall()
        return {"total": total, "users": [{"id": r["id"], "email": r["email"], "role": r["role"], "display_name": r["display_name"], "created_at": r["created_at"],
                                           "last_login_at": r["last_login_at"], "disabled": bool(r["disabled_at"])} for r in rows]}  # never hashes, never content

    def admin_set_disabled(self, admin_id: str, target_id: str, disabled: bool) -> None:
        if admin_id == target_id:
            raise AccountError(409, "not_allowed", "You can't disable your own account.")
        with self._db() as conn:
            t = conn.execute("SELECT id, role FROM users WHERE id = ?", (target_id,)).fetchone()
            if not t:
                raise not_found()
            if disabled and t["role"] == "admin" and conn.execute("SELECT COUNT(*) FROM users WHERE role = 'admin' AND disabled_at IS NULL").fetchone()[0] <= 1:
                raise AccountError(409, "not_allowed", "At least one administrator must stay enabled.")
            conn.execute("UPDATE users SET disabled_at = ? WHERE id = ?", (now_iso() if disabled else None, target_id))
            if disabled:
                conn.execute("DELETE FROM sessions WHERE user_id = ?", (target_id,))
            self._audit(conn, admin_id, "user_disabled" if disabled else "user_enabled", "user", target_id)

    def create_admin(self, email: str, password: str) -> dict:
        """For the command-line tool only: there is deliberately no HTTP route that creates an administrator."""
        return self.register(email, password, None, "cli", "cli", role="admin", force=True)["user"]

    # --------------------------------------------------------------------------------- legacy claim
    def claim_legacy(self, user_id: str, password: str, ip: str, ip_known: bool = True) -> dict:
        if not self.cfg.legacy_claim_enabled:
            raise AccountError(403, "claim_disabled", "Claiming earlier data is not enabled on this server.")
        legacy = Path(self.cfg.legacy_db_path)
        if not legacy.exists():
            raise AccountError(404, "no_legacy_data", "There is no earlier data to claim.")
        self._reauth(user_id, password, ip, ip_known)
        with self._db() as conn:
            if conn.execute("SELECT 1 FROM legacy_claims").fetchone():
                raise AccountError(409, "already_claimed", "The earlier data has already been claimed.")
            src = sqlite3.connect(f"file:{legacy.as_posix()}?mode=ro", uri=True, timeout=10)  # read-only: the legacy file is never modified
            src.row_factory = sqlite3.Row
            try:
                hist = src.execute("SELECT * FROM recommendation_history").fetchall()
                favs = src.execute("SELECT * FROM favorite_gifts").fetchall()
            finally:
                src.close()
            for h in hist:
                conn.execute("INSERT INTO owned_legacy_history(user_id, legacy_id, created_at, recipient, age, relationship, occasion, interests, personality, budget, selected_gifts) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                             (user_id, h["id"], h["created_at"], h["recipient"], h["age"], h["relationship"], h["occasion"], h["interests"], h["personality"], h["budget"], h["selected_gifts"]))
            for f in favs:
                conn.execute("INSERT INTO owned_legacy_favorites(user_id, legacy_id, created_at, gift_name, category, price, match_score, description, personalization) VALUES (?,?,?,?,?,?,?,?,?)",
                             (user_id, f["id"], f["created_at"], f["gift_name"], f["category"], f["price"], f["match_score"], f["description"], f["personalization"]))
            conn.execute("INSERT INTO legacy_claims(id, user_id, claimed_at, history_rows, favorites_rows) VALUES (1,?,?,?,?)", (user_id, now_iso(), len(hist), len(favs)))
            self._audit(conn, user_id, "legacy_claimed", "legacy", "1", {"history": len(hist), "favorites": len(favs)})
        return {"history_rows": len(hist), "favorites_rows": len(favs)}
