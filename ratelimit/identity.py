"""Who is making a request, as far as rate limiting is concerned.

* The anonymous SESSION id is a random token issued by the Next.js server and signed with HMAC-SHA256
  (`<id>.<signature>`). It is an anonymous rate-limiting identifier, NOT a verified user identity. The browser cannot choose
  its own: an unsigned or tampered token is treated as "no session".
* The IP is the DIRECT peer address. `X-Forwarded-For` (or any configured client-IP header) is read only when the direct
  peer is inside GIFTBRO_TRUSTED_PROXIES, which is empty by default. Nothing provider-specific is configured here.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import re
from dataclasses import dataclass
from typing import Mapping, Optional

from .config import LimitConfig

SESSION_HEADER = "x-giftbro-session"
NEW_SESSION_HEADER = "x-giftbro-new-session"
_SID = re.compile(r"^[A-Za-z0-9_-]{22,64}$")


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def sign_session(secret: str, sid: str) -> str:
    sig = hmac.new(secret.encode(), sid.encode(), hashlib.sha256).digest()
    return f"{sid}.{_b64(sig)}"


def verify_session(secret: str, token: Optional[str]) -> Optional[str]:
    """Return the session id if `token` is well formed and correctly signed, else None."""
    if not token or len(token) > 160 or token.count(".") != 1:
        return None
    sid, sig = token.split(".")
    if not _SID.match(sid):
        return None
    expected = sign_session(secret, sid).split(".")[1]
    return sid if hmac.compare_digest(sig.encode(), expected.encode()) else None


def _ip(value: str):
    try:
        return ipaddress.ip_address(value.strip())
    except ValueError:
        return None


def resolve_ip(peer: Optional[str], header_value: Optional[str], cfg: LimitConfig) -> str:
    """Direct peer unless it is an explicitly trusted proxy, in which case walk the forwarded list from the right."""
    peer = peer or "unknown"
    peer_ip = _ip(peer)
    if not (cfg.trusted_proxies and cfg.client_ip_header and header_value and peer_ip is not None):
        return peer
    if not any(peer_ip in net for net in cfg.trusted_proxies):
        return peer  # the sender is not a trusted proxy: ignore whatever it claims
    for part in reversed([p for p in header_value.split(",") if p.strip()]):
        ip = _ip(part)
        if ip is None:
            return peer  # malformed entry: do not guess
        if any(ip in net for net in cfg.trusted_proxies):
            continue  # one of our own proxies: keep walking left
        return str(ip)
    return peer


def is_shared_address(ip: str) -> bool:
    """True when `ip` cannot tell visitors apart: loopback (the Next.js server, or local development) or unknown.

    Behind our own Next.js server every visitor reaches the API from the same address, so a per-address counter would be one
    counter for EVERYONE (one visitor could lock all the others out). Until hosting is chosen and `GIFTBRO_TRUSTED_PROXIES` /
    `GIFTBRO_CLIENT_IP_HEADER` supply a real client address, per-address limits are therefore not applied to such addresses.
    """
    if not ip or ip == "unknown":  # no peer information at all
        return True
    parsed = _ip(ip)
    # A real peer is always an IP address. Anything else (for example the in-process test client's name) is treated as its own address.
    return parsed is not None and (parsed.is_loopback or parsed.is_unspecified)


@dataclass(frozen=True)
class Identity:
    ip: str
    session_id: Optional[str]  # verified id, or None
    new_session: bool  # the Next.js server just minted this session (counts against the new-session limit)
    ip_shared: bool = False  # the address is NOT a real client address (see is_shared_address): per-address limits are deferred

    @property
    def session_key(self) -> str:
        """Counter key for the session tiers. Requests without a verified session share one bucket per IP."""
        return self.session_id or f"nosession:{self.ip}"


def identity_from(headers: Mapping[str, str], peer: Optional[str], cfg: LimitConfig) -> Identity:
    h = {k.lower(): v for k, v in headers.items()}
    sid = verify_session(cfg.session_secret, h.get(SESSION_HEADER))
    ip = resolve_ip(peer, h.get(cfg.client_ip_header) if cfg.client_ip_header else None, cfg)
    # Only an authenticated (API-key) caller can send this, and only with a valid session.
    new = bool(sid) and h.get(NEW_SESSION_HEADER) == "1"
    shared = is_shared_address(ip) and not cfg.enforce_shared_ip_limits
    return Identity(ip=ip, session_id=sid, new_session=new, ip_shared=shared)


def log_id(secret: str, value: str) -> str:
    """Short keyed hash for logs, so raw IPs and session ids are not written to them."""
    return hmac.new(secret.encode(), value.encode(), hashlib.sha256).hexdigest()[:10]
