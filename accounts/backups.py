"""Encrypted, expiring backups of the accounts database.

Policy:
  * A backup is written only ENCRYPTED (AES-256-GCM) with a key the operator provides in GIFTBRO_BACKUP_KEY. Without a key, an operation that
    needs a backup (migrating or rolling back an existing database) is refused: personal data is never copied in the clear.
  * Every new backup is read back, decrypted, compared with the snapshot and integrity-checked before it counts. Nothing is written to disk
    unencrypted at any step (the snapshot is taken in memory).
  * A backup lives at most GIFTBRO_BACKUP_RETENTION_DAYS (default 30, never more than 30). Cleanup removes it one cleanup interval early, so a
    running server never keeps one longer than that. Cleanup runs at start-up, periodically while the API runs, after each new backup, and on demand.
    Files are only removed while something runs it: a server that is switched off removes them when it next starts.
  * Cleanup can delete ONLY files named exactly like a backup of THIS accounts database, in the backup folder. It never touches the active
    database, the legacy database, the preserved legacy backups, links, or anything else.
  * Logs carry counts only: no file paths, no names, no personal data.

Command line: `python -m accounts.backups key|create|list|cleanup|verify|restore` (see docs/ACCOUNTS.md).
Backups made by other means (file copies, hosting snapshots) are outside this policy.
"""
from __future__ import annotations

import base64
import binascii
import logging
import os
import re
import secrets
import sqlite3
import struct
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Mapping, Optional

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

logger = logging.getLogger("giftbro.backups")

MAX_RETENTION_DAYS = 30
MAGIC = b"GBBACKUP1\n"
_HEADER = struct.Struct(">Q")  # creation time, seconds since 1970 UTC
_NONCE = 12
SQLITE_MAGIC = b"SQLite format 3\x00"
PROTECTED_DIR = "legacy-db-backups"


class BackupError(Exception):
    """A backup could not be made, checked or restored. The message is safe to show an operator: it holds no key and no data."""


@dataclass(frozen=True)
class BackupPolicy:
    key: Optional[bytes] = None
    directory: Optional[Path] = None  # None: next to the database
    retention_days: int = MAX_RETENTION_DAYS
    cleanup_hours: int = 6
    protected: tuple = ()  # files that must never be deleted (the legacy database)

    def __repr__(self) -> str:  # the key never appears in a log or traceback
        return f"BackupPolicy(key={'set' if self.key else 'not set'}, retention_days={self.retention_days}, cleanup_hours={self.cleanup_hours})"

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None, protected: tuple = ()) -> "BackupPolicy":
        env = os.environ if env is None else env
        raw = (env.get("GIFTBRO_BACKUP_KEY") or "").strip()
        key = None
        if raw:
            try:
                key = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
            except (binascii.Error, ValueError):
                raise BackupError("GIFTBRO_BACKUP_KEY is not valid. Generate one with: python -m accounts.backups key") from None
            if len(key) != 32 or len(set(key)) < 8:
                raise BackupError("GIFTBRO_BACKUP_KEY must be 32 random bytes. Generate one with: python -m accounts.backups key")

        def whole(name: str, default: int, low: int, high: int) -> int:
            text = (env.get(name) or "").strip()
            if not text:
                return default
            if not text.isdigit() or not low <= int(text) <= high:
                raise BackupError(f"{name} must be a whole number from {low} to {high}.")
            return int(text)

        folder = (env.get("GIFTBRO_BACKUP_DIR") or "").strip()
        return cls(key=key, directory=Path(folder) if folder else None,
                   retention_days=whole("GIFTBRO_BACKUP_RETENTION_DAYS", MAX_RETENTION_DAYS, 1, MAX_RETENTION_DAYS),
                   cleanup_hours=whole("GIFTBRO_BACKUP_CLEANUP_HOURS", 6, 1, 23), protected=tuple(protected))

    def folder(self, db_path: Path) -> Path:
        return self.directory or Path(db_path).parent


def new_key() -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _pattern(db_path: Path) -> re.Pattern:
    return re.compile(rf"^{re.escape(Path(db_path).name)}\.bak-(\d{{14}})-[a-z0-9-]+(\.enc)?(\.part)?$")


def _snapshot(db_path: Path) -> bytes:
    """A consistent copy of the database, held in memory."""
    source = sqlite3.connect(str(db_path), timeout=10)
    try:
        return source.serialize()
    finally:
        source.close()


def _check_database(image: bytes) -> None:
    conn = sqlite3.connect(":memory:")
    try:
        conn.deserialize(image)
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise BackupError("The backup's database failed its integrity check.")
    except sqlite3.Error:
        raise BackupError("The backup does not contain a readable database.") from None
    finally:
        conn.close()


def decrypt(path: Path, policy: BackupPolicy) -> tuple[bytes, datetime]:
    if policy.key is None:
        raise BackupError("No backup key is configured (GIFTBRO_BACKUP_KEY), so the backup cannot be read.")
    blob = Path(path).read_bytes()
    head = len(MAGIC) + _HEADER.size
    if not blob.startswith(MAGIC) or len(blob) < head + _NONCE + 16:
        raise BackupError("This is not a GiftBro encrypted backup.")
    try:
        image = AESGCM(policy.key).decrypt(blob[head:head + _NONCE], blob[head + _NONCE:], blob[:head])
    except InvalidTag:
        raise BackupError("The backup could not be decrypted: the key is different or the file was changed.") from None
    return image, datetime.fromtimestamp(_HEADER.unpack(blob[len(MAGIC):head])[0], timezone.utc)


def verify(path: Path, policy: BackupPolicy) -> None:
    image, _ = decrypt(path, policy)
    _check_database(image)


def create(db_path: Path, tag: str, policy: BackupPolicy, now: Optional[datetime] = None) -> Path:
    """Write one verified, encrypted backup. Raises (and leaves no file) if it cannot be done completely."""
    db_path, now = Path(db_path), now or _now()
    if policy.key is None:
        raise BackupError("A backup is required but GIFTBRO_BACKUP_KEY is not set, so nothing was changed. "
                          "Generate a key with `python -m accounts.backups key`, keep it somewhere safe outside this folder, and set it.")
    image = _snapshot(db_path)
    header = MAGIC + _HEADER.pack(int(now.timestamp()))
    nonce = secrets.token_bytes(_NONCE)
    sealed = header + nonce + AESGCM(policy.key).encrypt(nonce, image, header)
    folder = policy.folder(db_path)
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"{db_path.name}.bak-{now:%Y%m%d%H%M%S}-{tag}"
    dest, n = folder / f"{stem}.enc", 1
    while dest.exists():
        dest, n = folder / f"{stem}-{n}.enc", n + 1
    part = dest.with_name(dest.name + ".part")
    try:
        with open(part, "xb") as fh:
            fh.write(sealed)
            fh.flush()
            os.fsync(fh.fileno())
        back, _ = decrypt(part, policy)
        if back != image:
            raise BackupError("The backup did not read back identically.")
        _check_database(back)
        os.replace(part, dest)
    finally:
        part.unlink(missing_ok=True)
    logger.info("backup created and verified (encrypted)")
    cleanup(db_path, policy, now)
    return dest


def listing(db_path: Path, policy: BackupPolicy) -> list[Path]:
    """The files cleanup is allowed to consider: regular files in the backup folder named like a backup of this database."""
    folder = policy.folder(db_path)
    if not folder.is_dir():
        return []
    pattern = _pattern(db_path)
    protected = {os.path.normcase(str(Path(p).resolve())) for p in (db_path, *policy.protected)}
    out = []
    for f in folder.iterdir():
        if (pattern.match(f.name) and not f.is_symlink() and f.is_file() and PROTECTED_DIR not in f.resolve().parts
                and os.path.normcase(str(f.resolve())) not in protected):
            out.append(f)
    return sorted(out)


def _born(f: Path, db_path: Path, now: datetime) -> datetime:
    """When a backup was made: the earlier of the time in its name and the time sealed in its header, so neither renaming nor copying makes it
    younger. A name from the future (beyond a day of clock error) is not believed: the file's own modification time is used."""
    stamp = _pattern(db_path).match(f.name).group(1)
    try:
        named = datetime.strptime(stamp, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    except ValueError:
        named = None
    if named is None or named > now + timedelta(days=1):
        named = datetime.fromtimestamp(f.stat().st_mtime, timezone.utc)
    try:
        with open(f, "rb") as fh:
            head = fh.read(len(MAGIC) + _HEADER.size)
        if head.startswith(MAGIC) and len(head) == len(MAGIC) + _HEADER.size:
            sealed = datetime.fromtimestamp(_HEADER.unpack(head[len(MAGIC):])[0], timezone.utc)
            named = min(named, sealed)
    except (OSError, OverflowError, ValueError):
        pass
    return named


def cleanup(db_path: Path, policy: BackupPolicy, now: Optional[datetime] = None) -> dict:
    """Remove expired backups (and abandoned partial files older than an hour). Returns counts; logs counts only."""
    now = now or _now()
    limit = timedelta(days=policy.retention_days) - timedelta(hours=policy.cleanup_hours)
    removed = kept = failed = 0
    for f in listing(db_path, policy):
        try:
            age = now - _born(f, db_path, now)
            if age >= limit or (f.name.endswith(".part") and age >= timedelta(hours=1)):
                f.unlink()
                removed += 1
            else:
                kept += 1
        except OSError:
            failed += 1
    if removed or failed:
        logger.info("backup cleanup: %d expired removed, %d kept, %d could not be removed", removed, kept, failed)
    return {"removed": removed, "kept": kept, "failed": failed}


def status(db_path: Path, policy: BackupPolicy) -> dict:
    """What can truthfully be said about the backups that exist right now: "none", "verified" (every one decrypts to a sound database) or
    "unverified" (at least one could not be checked, for example an old plain copy or a different key)."""
    files = [f for f in listing(db_path, policy) if not f.name.endswith(".part")]
    if not files:
        return {"retention_days": policy.retention_days, "encryption": "none"}
    try:
        for f in files:
            verify(f, policy)
        state = "verified"
    except (BackupError, OSError):
        state = "unverified"
    return {"retention_days": policy.retention_days, "encryption": state}


# ------------------------------------------------------------------------------------------------------------ periodic cleanup
def start_maintenance(db_path: Path, policy: BackupPolicy) -> threading.Event:
    """Clean up now and then every `cleanup_hours` on a background thread. Set the returned event to stop. A failure never stops the server."""
    stop = threading.Event()

    def loop() -> None:
        while True:
            try:
                cleanup(db_path, policy)
            except Exception:  # noqa: BLE001 - logged without details, retried at the next interval
                logger.error("backup cleanup failed; it will be tried again")
            if stop.wait(policy.cleanup_hours * 3600):
                return

    threading.Thread(target=loop, name="giftbro-backup-cleanup", daemon=True).start()
    return stop


def main(argv=None) -> int:
    import argparse
    import sys

    from .config import AccountsConfig

    p = argparse.ArgumentParser(prog="python -m accounts.backups")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, text in (("key", "print a new random backup key (store it yourself; it is not saved anywhere)"), ("create", "back up the accounts database now"),
                       ("list", "list backups and how old they are"), ("cleanup", "remove expired backups"), ("verify", "decrypt and check every backup")):
        sub.add_parser(name, help=text)
    r = sub.add_parser("restore", help="decrypt one backup into a NEW file (never overwrites)")
    r.add_argument("backup")
    r.add_argument("output")
    args = p.parse_args(argv)
    if args.cmd == "key":
        print(new_key())
        return 0
    try:
        cfg = AccountsConfig.from_env()
        db, policy = cfg.db_path, cfg.backups
        if args.cmd == "create":
            print(create(db, "manual", policy).name)
        elif args.cmd == "list":
            for f in listing(db, policy):
                print(f"{f.name}  {(_now() - _born(f, db, _now())).days} days old")
            print(status(db, policy))
        elif args.cmd == "cleanup":
            print(cleanup(db, policy))
        elif args.cmd == "verify":
            result = status(db, policy)
            print(result)
            return 0 if result["encryption"] != "unverified" else 1
        else:
            out = Path(args.output)
            if out.exists():
                raise BackupError("The output file already exists. Choose a new name; nothing was overwritten.")
            image, made = decrypt(Path(args.backup), policy)
            _check_database(image)
            with open(out, "xb") as fh:
                fh.write(image)
            print(f"Restored the backup made {made:%Y-%m-%d %H:%M} UTC. The restored file is NOT encrypted: protect it, and delete it when done.")
    except Exception as e:  # noqa: BLE001
        print(f"Failed: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    import sys

    sys.exit(main())
