"""Live product discovery: fan out to providers, collect listings, report exactly what happened."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Optional

from .cache import ProviderCache
from .providers import RetailerProvider, get_providers
from .providers.base import ProviderError, ProviderNotConfigured
from .schemas import ProviderStatus, RawListing, Requirement, utcnow

cache = ProviderCache()


def _search_one(p: RetailerProvider, query: str, req: Requirement) -> list[RawListing]:
    key = cache.key(p.name, query, req.budget_min, req.budget_max)
    hit = cache.get(key, p.cache_ttl_seconds)
    if hit is not None:
        return hit
    listings = p.search(query, max_price=req.budget_max, min_price=req.budget_min, limit=10)
    cache.put(key, listings)
    return listings


def discover(queries: list[str], req: Requirement, providers: Optional[list[RetailerProvider]] = None,
             timeout: float = 12.0) -> tuple[list[tuple[str, RawListing]], list[ProviderStatus]]:
    """Run every query on every configured provider (providers are independent: one failing never blocks others).

    Returns ([(query, listing)], per-provider status). Nothing is fabricated: a provider that is not configured,
    times out or errors contributes zero listings and an honest status.
    """
    providers = providers if providers is not None else get_providers()
    if req.only_retailers:
        wanted = {r.lower() for r in req.only_retailers}
        active = [p for p in providers if p.name in wanted]
    else:
        active = providers
    statuses: dict[str, ProviderStatus] = {}
    results: list[tuple[str, RawListing]] = []

    for p in providers:
        if p not in active:
            statuses[p.name] = ProviderStatus(provider=p.name, display_name=p.display_name, state="skipped",
                                              message="Excluded by your retailer preference.",
                                              verified_live=p.verified_live)
        elif not p.is_configured():
            statuses[p.name] = ProviderStatus(provider=p.name, display_name=p.display_name, state="not_configured",
                                              message=p.unconfigured_message(), verified_live=p.verified_live)

    runnable = [p for p in active if p.is_configured()]
    jobs = [(p, q) for p in runnable for q in queries]

    def run(job):
        p, q = job
        try:
            return p, q, _search_one(p, q, req), None
        except ProviderNotConfigured as e:
            return p, q, [], ("not_configured", str(e))
        except ProviderError as e:
            return p, q, [], ("error", str(e))
        except Exception:  # an adapter bug must never take the whole search down or leak internals
            return p, q, [], ("error", f"{p.display_name} returned an unexpected error.")

    if jobs:
        with ThreadPoolExecutor(max_workers=min(8, len(jobs))) as ex:
            futures = [ex.submit(run, j) for j in jobs]
            outcomes = []
            for f, j in zip(futures, jobs):
                try:
                    outcomes.append(f.result(timeout=timeout))
                except Exception:
                    outcomes.append((j[0], j[1], [], ("unavailable", f"{j[0].display_name} did not respond in time.")))
        per: dict[str, list] = {}
        for p, q, listings, err in outcomes:
            per.setdefault(p.name, []).append((p, q, listings, err))
            for l in listings:
                results.append((q, l))
        for p in runnable:
            rows = per.get(p.name, [])
            errs = [e for _, _, _, e in rows if e]
            count = sum(len(ls) for _, _, ls, _ in rows)
            if errs and count == 0:
                statuses[p.name] = ProviderStatus(
                    provider=p.name, display_name=p.display_name,
                    state="unavailable" if errs[0][0] == "unavailable" else "error", message=errs[0][1],
                    checked_at=utcnow(), verified_live=p.verified_live)
            else:
                msg = p.integration_note if not p.verified_live else ""
                if errs:
                    msg = (msg + " Some searches failed: " + errs[0][1]).strip()
                statuses[p.name] = ProviderStatus(provider=p.name, display_name=p.display_name, state="ok",
                                                  message=msg, result_count=count, checked_at=utcnow(),
                                                  verified_live=p.verified_live)
    ordered = [statuses[p.name] for p in providers if p.name in statuses]
    return results, ordered
