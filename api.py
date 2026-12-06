import logging
import os

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader

import ratelimit
from security import (
    RateLimiter,
    api_keys_configured,
    is_production,
    protect_logs,
    verify_api_key,
)

logger = logging.getLogger("giftbro.api")
protect_logs()

# Interactive docs are only exposed outside production.
_docs = not is_production()

@asynccontextmanager
async def _lifespan(_app):
    """While the API runs, expired backups of the accounts database are removed at start-up and then periodically (accounts/backups.py)."""
    from accounts import backups
    from accounts.config import AccountsConfig

    stop = None
    try:
        cfg = AccountsConfig.from_env()
        stop = backups.start_maintenance(cfg.db_path, cfg.backups)
    except Exception:  # noqa: BLE001 - a configuration problem surfaces on the account routes; the rest of the API still starts
        logging.getLogger("giftbro.backups").error("backup cleanup could not start: check the account and backup settings")
    yield
    if stop is not None:
        stop.set()


app = FastAPI(
    lifespan=_lifespan,
    title="GiftBro AI API",
    description=(
        "GiftBro gift discovery and accounts API."
    ),
    version="1.0.0",
    docs_url="/docs" if _docs else None,
    redoc_url="/redoc" if _docs else None,
    openapi_url="/openapi.json" if _docs else None,
)

# ------------------------------------------------------------
# CORS: no cross-origin access unless origins are explicitly allowed.
# ------------------------------------------------------------

_origins = [
    o.strip()
    for o in os.getenv("GIFTBRO_CORS_ORIGINS", "").split(",")
    if o.strip() and o.strip() != "*"
]

if _origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-API-Key"],
        max_age=600,
    )


# ------------------------------------------------------------
# Security headers
# ------------------------------------------------------------

@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    # The API serves JSON only (plus the dev-only Swagger UI).
    if not request.url.path.startswith(("/docs", "/redoc")):
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; frame-ancestors 'none'"
        )
    if os.getenv("GIFTBRO_HTTPS", "").lower() in {"1", "true", "yes"}:
        response.headers["Strict-Transport-Security"] = (
            "max-age=31536000; includeSubDomains"
        )
    return response


# ------------------------------------------------------------
# Request-size limit and safe validation errors (security audit)
# ------------------------------------------------------------

# No legitimate request to this API is larger than a few kilobytes (messages are capped at 1000 characters, account forms at a few
# hundred). Without a limit the whole body of any request, however large, is read into memory before validation can reject it.
MAX_BODY_BYTES = int(os.getenv("GIFTBRO_MAX_BODY_BYTES", "100000"))


class BodySizeLimit:
    """Pure ASGI middleware: refuses a request body above the limit with HTTP 413, whether it declares its size or streams it."""

    def __init__(self, app, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def _reject(self, send, status: int, detail: str):
        body = ('{"detail":"%s"}' % detail).encode()
        await send({"type": "http.response.start", "status": status, "headers": [
            (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), (b"connection", b"close"),
            (b"x-content-type-options", b"nosniff"), (b"cache-control", b"no-store")]})
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            return await self.app(scope, receive, send)
        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None:
            try:
                if int(declared) > self.max_bytes:
                    return await self._reject(send, 413, "Request too large.")
            except ValueError:
                return await self._reject(send, 400, "Invalid Content-Length.")
        seen = 0
        started = False
        rejected = False

        async def tracking_send(message):
            nonlocal started
            if rejected:
                return  # we already answered 413; whatever the application tries to send now is dropped
            started = started or message["type"] == "http.response.start"
            await send(message)

        async def limited_receive():
            nonlocal seen, rejected
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > self.max_bytes and not rejected:
                    # Answer here and make the application see a dropped connection. (Raising instead would be turned into
                    # "400 error parsing the body" by the framework's own body reader.)
                    rejected = True
                    if not started:
                        await self._reject(send, 413, "Request too large.")
                    return {"type": "http.disconnect"}
            return message

        await self.app(scope, limited_receive, tracking_send)


app.add_middleware(BodySizeLimit, max_bytes=MAX_BODY_BYTES)


@app.exception_handler(RequestValidationError)
async def _validation_error(_request: Request, exc: RequestValidationError):
    """FastAPI's default 422 body echoes the offending input back (for example an over-long password). Return only where and why."""
    errors = [{"type": e.get("type"), "loc": [str(x) for x in e.get("loc", [])], "msg": e.get("msg")} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errors})


# ------------------------------------------------------------
# Rate limiting + authentication
# ------------------------------------------------------------

limiter = RateLimiter()
RECOMMEND_LIMIT = int(os.getenv("GIFTBRO_RECOMMEND_LIMIT", "20"))  # per minute
AUTH_FAIL_LIMIT = int(os.getenv("GIFTBRO_AUTH_FAIL_LIMIT", "10"))  # per minute

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def _client_id(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _too_many(retry_after: int) -> HTTPException:
    return HTTPException(
        status_code=429,
        detail="Too many requests. Please slow down.",
        headers={"Retry-After": str(retry_after)},
    )


def require_api_key(
    request: Request,
    key: str | None = Depends(_api_key_header),
) -> None:
    """Deny-by-default: no configured key means no access."""
    client = _client_id(request)

    if not api_keys_configured():
        raise HTTPException(
            status_code=503,
            detail="API authentication is not configured on the server.",
        )

    if not verify_api_key(key):
        ok, retry = limiter.check(f"authfail:{client}", AUTH_FAIL_LIMIT, 60)
        if not ok:
            raise _too_many(retry)
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing API key.",
            headers={"WWW-Authenticate": "ApiKey"},
        )

    ok, retry = limiter.check(f"recommend:{client}", RECOMMEND_LIMIT, 60)
    if not ok:
        raise _too_many(retry)


# ------------------------------------------------------------
# Conversational live product discovery (primary recommendation flow).
# The earlier catalogue endpoint (/recommend) is retired: see the end of this file.
# ------------------------------------------------------------

from discovery.api_routes import make_router  # noqa: E402


def _discovery_auth(request: Request, key: str | None = Depends(_api_key_header)) -> None:
    """Same deny-by-default API-key check as /recommend, without consuming its rate-limit bucket."""
    client = _client_id(request)
    if not api_keys_configured():
        raise HTTPException(status_code=503, detail="API authentication is not configured on the server.")
    if not verify_api_key(key):
        ok, retry = limiter.check(f"authfail:{client}", AUTH_FAIL_LIMIT, 60)
        if not ok:
            raise _too_many(retry)
        raise HTTPException(status_code=401, detail="Invalid or missing API key.",
                            headers={"WWW-Authenticate": "ApiKey"})


# Discovery rate limits (per session, per IP, new conversations, new sessions) and the AI budget are configured from
# environment variables by the `ratelimit` package. Invalid configuration stops the API from starting.
ratelimit.configure()


@app.exception_handler(ratelimit.RateLimitError)
async def _rate_limited_handler(_request: Request, exc: ratelimit.RateLimitError):
    return JSONResponse(status_code=exc.status, content=exc.body(), headers=exc.headers())


app.include_router(make_router(_discovery_auth))


# Accounts (roadmap Phase 5): registration, login, sessions, recipients, consents, dashboard. The account database is a separate
# file, created and migrated on first use; anonymous visitors are unaffected.
from accounts import AccountError  # noqa: E402
from accounts.routes import make_router as make_accounts_router  # noqa: E402


@app.exception_handler(AccountError)
async def _account_error_handler(_request: Request, exc: AccountError):
    return JSONResponse(status_code=exc.status, content=exc.body(), headers=exc.headers())


app.include_router(make_accounts_router(_discovery_auth))


@app.get("/")
def root():
    return {
        "name": "GiftBro AI",
        "status": "online",
        "version": "1.0.0",
    }


@app.get("/health")
def health():
    return {
        "status": "healthy",
    }


RETIRED = "This feature has been retired. Use conversational discovery."


@app.post("/recommend", dependencies=[Depends(require_api_key)])
def recommend_retired():
    """Retired before public launch: it saved a recipient's details to the legacy database with no account and no consent. The request
    body is never read, nothing is stored, and this API no longer opens the legacy database at all."""
    return JSONResponse(status_code=410, content={"detail": RETIRED, "code": "gone"})


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    logger.exception("Unhandled error")
    return JSONResponse(
        status_code=500, content={"detail": "Internal server error."}
    )
