"""TEST-ONLY entry point: the real API with a rate-limit clock the end-to-end tests can move forward.

The production application is `api:app`. It never imports this file, has no clock route and reads none of the variables below. This module
exists so a browser test can prove "the window expires and the request is allowed again" without sleeping for the window.

It refuses to start unless ALL of these hold: GIFTBRO_ENV=development, GIFTBRO_E2E_CLOCK=1 and a GIFTBRO_E2E_CLOCK_TOKEN of at least 16
characters. The one extra route answers only loopback callers presenting that token, and can only move time FORWARD. No limit is changed:
the same limiter, policy and configuration run as in production; only where the store reads "now" differs.

Used by frontend/playwright.config.ts for one isolated stack:  python -m uvicorn tests.support.e2e_clock_api:app
"""
from __future__ import annotations

import functools
import hmac
import os
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

_TOKEN = os.getenv("GIFTBRO_E2E_CLOCK_TOKEN", "")
if os.getenv("GIFTBRO_ENV", "").strip().lower() != "development" or os.getenv("GIFTBRO_E2E_CLOCK") != "1" or len(_TOKEN) < 16:
    raise RuntimeError("The test clock API is for isolated end-to-end tests only (GIFTBRO_ENV=development, GIFTBRO_E2E_CLOCK=1 and a clock token are required).")

from fastapi import HTTPException, Request  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

import ratelimit  # noqa: E402
from ratelimit import MemoryStore, runtime  # noqa: E402


class SteppableClock:
    """The monotonic clock plus an offset that only ever grows."""

    def __init__(self) -> None:
        self._offset = 0.0
        self._lock = threading.Lock()

    def __call__(self) -> float:
        with self._lock:
            return time.monotonic() + self._offset

    def advance(self, seconds: float) -> float:
        if not 0 < seconds <= 86_400:
            raise ValueError("advance by more than 0 and at most one day")
        with self._lock:
            self._offset += seconds
            return self._offset


clock = SteppableClock()
runtime.MemoryStore = functools.partial(MemoryStore, clock=clock)  # every store built from now on reads the test clock

import api  # noqa: E402

ratelimit.configure()  # rebuild, in case a store was created before the line above took effect
app = api.app

LOOPBACK = {"127.0.0.1", "::1"}


class Advance(BaseModel):
    model_config = {"extra": "forbid"}
    seconds: float = Field(gt=0, le=86_400)


@app.post("/__test__/clock/advance", include_in_schema=False)
def advance(body: Advance, request: Request):
    if not request.client or request.client.host not in LOOPBACK or not hmac.compare_digest(request.headers.get("x-test-clock-token", "").encode(), _TOKEN.encode()):
        raise HTTPException(status_code=404, detail="Not Found")
    return {"advanced_total": clock.advance(body.seconds)}
