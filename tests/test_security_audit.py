"""Security audit tests (isolated test data; nothing contacts Gemini, retailers or the real databases).

Covers: deny-by-default on every route, admin authorisation (401/403), invalid authentication, IDOR payloads, SQL-injection payloads,
validation-error leakage, request-size limits, production/CORS/HSTS behaviour (subprocesses: these are decided at import time),
password-hash properties, error-message leakage and environment-variable exposure.  Run: python -m unittest tests.test_security_audit -v
"""
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("GIFTBRO_API_KEYS", "test-key-0123456789abcdef")
os.environ.setdefault("GIFTBRO_SESSION_SECRET", "test-session-secret-0123456789abcdef-giftbro")

import database  # noqa: E402

_TMP = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
database.DB_FILE = Path(_TMP.name) / "security_audit_unused.db"
database.initialize_database()

import security  # noqa: E402
from argon2 import PasswordHasher  # noqa: E402

import accounts  # noqa: E402
import ratelimit  # noqa: E402

SECRET = "0123456789abcdef0123456789abcdef"
KEY = os.environ["GIFTBRO_API_KEYS"].split(",")[0]
PW = "Zebra-Quartz-Lemon-9"
_REAL = security._hasher


def setUpModule():
    security._hasher = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)  # tests only


def tearDownModule():
    security._hasher = _REAL


def q(path, sql, *a):
    c = sqlite3.connect(str(path))
    try:
        cur = c.execute(sql, a)
        c.commit()
        return cur.fetchall()
    finally:
        c.close()


class AppCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import api
        from fastapi.testclient import TestClient
        cls.api = api
        cls.TC = TestClient

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "audit.db"
        ratelimit.configure({"GIFTBRO_ENV": "development", "GIFTBRO_SESSION_SECRET": SECRET, "GIFTBRO_LIMIT_IP_PER_MIN": "1000000",
                             "GIFTBRO_LIMIT_SESSION_PER_MIN": "1000000", "GIFTBRO_LIMIT_NEW_SESSIONS_PER_MIN": "1000000",
                             "GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS": "1000000"})
        self.addCleanup(lambda: ratelimit.configure())
        self.api.limiter.reset()
        self.acc = accounts.configure({"GIFTBRO_ACCOUNTS_DB": str(self.db), "GIFTBRO_LEGACY_DB": str(Path(self.tmp.name) / "none.db")}, secret=SECRET)
        self.c = self.TC(self.api.app, raise_server_exceptions=False)

    def H(self, user=None):
        h = {"X-API-Key": KEY}
        if user:
            h.update({"X-GiftBro-Auth": user["session_token"], "X-CSRF-Token": user["csrf_token"]})
        return h

    def signup(self, email, pw=PW):
        return self.acc.register(email, pw, None, "9.9.9.9", "t")


class RouteAuthorisationTests(AppCase):
    def routes(self):
        for path, ops in self.api.app.openapi()["paths"].items():
            for m in ops:
                if m.upper() in ("GET", "POST", "PUT", "PATCH", "DELETE"):
                    yield m.upper(), re.sub(r"\{[^}]+\}", "00000000-0000-0000-0000-000000000000", path)

    def test_every_route_except_root_and_health_refuses_a_caller_without_the_api_key(self):
        seen = 0
        for m, p in self.routes():
            if p in ("/", "/health"):
                continue
            self.api.limiter.reset()  # the key-guessing limiter is tested separately below
            r = self.c.request(m, p, json={} if m != "GET" else None)
            self.assertEqual(r.status_code, 401, f"{m} {p}")
            seen += 1
        self.assertGreaterEqual(seen, 30)  # the inventory really covered the account, discovery and admin routes

    def test_guessing_api_keys_is_rate_limited(self):
        self.api.limiter.reset()
        codes = [self.c.get("/discover/providers", headers={"X-API-Key": f"guess-{i}-0123456789abcdef"}).status_code for i in range(14)]
        self.assertEqual(codes[:10], [401] * 10)
        self.assertEqual(set(codes[10:]), {429})

    def test_admin_routes_401_unauthenticated_403_for_users_200_for_admins(self):
        admin = self.acc.create_admin("root@example.com", PW)
        a = self.acc.login("root@example.com", PW, "9.9.9.9", "t")
        u = self.signup("someone@example.com")
        target = u["user"]["id"]
        for m, p in (("GET", "/admin/users"), ("POST", f"/admin/users/{target}/disable"), ("POST", f"/admin/users/{target}/enable")):
            self.assertEqual(self.c.request(m, p, headers={"X-API-Key": KEY}).status_code, 401, p)  # key only, no login
            self.assertEqual(self.c.request(m, p).status_code, 401, p)  # nothing at all
            r = self.c.request(m, p, headers=self.H(u))
            self.assertEqual((r.status_code, r.json()["code"]), (403, "forbidden"), p)  # signed in, wrong role
            self.assertNotIn("password", r.text.lower())
        self.assertEqual(self.c.get("/admin/users", headers=self.H(a)).status_code, 200)
        self.assertEqual(self.c.post(f"/admin/users/{target}/disable", headers=self.H(a)).status_code, 204)
        self.assertEqual(admin["role"], "admin")

    def test_admin_action_needs_csrf_even_for_an_admin(self):
        self.acc.create_admin("root@example.com", PW)
        a = self.acc.login("root@example.com", PW, "9.9.9.9", "t")
        h = {"X-API-Key": KEY, "X-GiftBro-Auth": a["session_token"]}  # no CSRF header
        r = self.c.post("/admin/users/x/disable", headers=h)
        self.assertEqual((r.status_code, r.json()["code"]), (403, "csrf_failed"))

    def test_no_http_route_can_create_an_administrator_or_change_a_role(self):
        for body in ({"email": "e@example.com", "password": PW, "role": "admin"}, {"email": "e@example.com", "password": PW, "is_admin": True}):
            self.assertEqual(self.c.post("/auth/register", json=body, headers={"X-API-Key": KEY}).status_code, 422)
        u = self.signup("plain@example.com")
        r = self.c.patch("/account/profile", json={"role": "admin"}, headers=self.H(u))
        self.assertEqual(r.status_code, 422)
        self.assertEqual(q(self.db, "SELECT role FROM users WHERE email = 'plain@example.com'")[0][0], "user")

    def test_invalid_authentication_material_is_rejected(self):
        for bad in ("", "x", "A" * 300, "../../etc/passwd", "' OR '1'='1", "null", "Bearer abc"):
            r = self.c.get("/auth/me", headers={"X-API-Key": KEY, "X-GiftBro-Auth": bad})
            self.assertEqual(r.status_code, 401, repr(bad))
        for bad in ("", "x", "' OR '1'='1", KEY + "x", KEY[:-1], KEY.upper()):
            self.assertEqual(self.c.get("/discover/providers", headers={"X-API-Key": bad}).status_code, 401, repr(bad))


class InjectionAndLeakageTests(AppCase):
    PAYLOADS = ["' OR '1'='1", "'; DROP TABLE users; --", "\" OR 1=1 --", "<script>alert(1)</script>", "<img src=x onerror=alert(1)>", "../../../../etc/passwd",
                "${7*7}", "{{7*7}}", "\x00null\x00", "%00", "' UNION SELECT password_hash FROM users --"]

    def test_sql_injection_payloads_are_stored_as_plain_text_and_never_executed(self):
        u = self.signup("sqli@example.com")
        for i, pl in enumerate(self.PAYLOADS):
            r = self.c.post("/recipients", json={"name": pl[:80] or "x", "relationship": pl[:60]}, headers=self.H(u))
            self.assertIn(r.status_code, (201, 422), pl)
        names = [r[0] for r in q(self.db, "SELECT name FROM recipients")]
        self.assertTrue(any("DROP TABLE" in n for n in names))  # stored literally, as data
        self.assertEqual(q(self.db, "SELECT COUNT(*) FROM users")[0][0], 1)  # every table survived
        for pl in self.PAYLOADS:  # sign-in with injection strings never works and never errors out
            r = self.c.post("/auth/login", json={"email": pl[:100], "password": pl[:100]}, headers={"X-API-Key": KEY})
            self.assertIn(r.status_code, (401, 422, 429), pl)
        r = self.c.get(f"/recipients/{self.PAYLOADS[0]}", headers=self.H(u))
        self.assertEqual(r.status_code, 404)

    def test_discovery_survives_hostile_text_and_returns_it_only_as_data(self):
        for pl in self.PAYLOADS[:6]:
            r = self.c.post("/discover/conversations", json={"message": pl}, headers={"X-API-Key": KEY})
            self.assertEqual(r.status_code, 200, pl)
            self.assertTrue(r.headers["content-type"].startswith("application/json"))  # never HTML, so a payload can't run in a browser
            self.assertEqual(r.headers["x-content-type-options"], "nosniff")

    def test_stored_text_comes_back_unchanged_as_json_not_html(self):
        u = self.signup("xss@example.com")
        pl = "<img src=x onerror=alert(1)>"
        rid = self.c.post("/recipients", json={"name": pl}, headers=self.H(u)).json()["id"]
        r = self.c.get(f"/recipients/{rid}", headers=self.H(u))
        self.assertTrue(r.headers["content-type"].startswith("application/json"))
        self.assertEqual(r.json()["name"], pl)

    def test_validation_errors_never_echo_the_submitted_values(self):
        secret = "S3cret-Value-" + "x" * 150
        r = self.c.post("/auth/register", json={"email": "leak@example.com", "password": secret}, headers={"X-API-Key": KEY})
        self.assertEqual(r.status_code, 422)
        self.assertNotIn(secret, r.text)
        self.assertNotIn('"input"', r.text)
        self.assertEqual(sorted(r.json()["detail"][0]), ["loc", "msg", "type"])
        r = self.c.post("/auth/login", json={"email": "e@example.com", "password": secret, "extra": secret}, headers={"X-API-Key": KEY})
        self.assertNotIn(secret, r.text)

    def test_internal_errors_return_a_generic_body_with_no_trace_path_or_secret(self):
        from discovery import api_routes
        original = api_routes.service.handle
        api_routes.service.handle = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom at C:/app/secret_config.py key=abc123"))
        try:
            with self.assertLogs("giftbro.discovery", level="ERROR"):  # the detail goes to the server log only
                r = self.c.post("/discover/conversations", json={}, headers={"X-API-Key": KEY})
        finally:
            api_routes.service.handle = original
        self.assertEqual((r.status_code, r.json()), (500, {"detail": "Internal server error."}))
        self.assertNotRegex(r.text, r"secret_config|abc123|Traceback|File ")

    def test_unknown_paths_and_wrong_methods_reveal_nothing(self):
        self.assertEqual(self.c.get("/nope").json(), {"detail": "Not Found"})
        for m, p in (("PUT", "/health"), ("DELETE", "/"), ("POST", "/health"), ("TRACE", "/")):
            self.assertIn(self.c.request(m, p).status_code, (405, 404), (m, p))
        self.assertNotIn("server", {k.lower() for k in self.c.get("/health").headers})  # no server banner

    def test_response_headers_on_the_api(self):
        h = self.c.get("/health").headers
        self.assertEqual(h["content-security-policy"], "default-src 'none'; frame-ancestors 'none'")
        self.assertEqual((h["x-frame-options"], h["x-content-type-options"], h["referrer-policy"], h["cache-control"]), ("DENY", "nosniff", "no-referrer", "no-store"))
        self.assertNotIn("strict-transport-security", h)  # HSTS only when HTTPS is declared (GIFTBRO_HTTPS)


class RequestSizeTests(AppCase):
    def test_oversized_bodies_are_refused_before_validation_whether_declared_or_streamed(self):
        big = b'{"message":"' + b"x" * 200_000 + b'"}'
        r = self.c.post("/discover/conversations", content=big, headers={"X-API-Key": KEY, "content-type": "application/json"})
        self.assertEqual((r.status_code, r.json()), (413, {"detail": "Request too large."}))

        def chunks():  # no Content-Length: a streamed (chunked) body
            for _ in range(40):
                yield b"x" * 5000
        r = self.c.post("/auth/login", content=chunks(), headers={"X-API-Key": KEY, "content-type": "application/json"})
        self.assertEqual(r.status_code, 413)

    def test_normal_requests_are_unaffected_and_reads_have_no_limit(self):
        ok = self.c.post("/discover/conversations", json={"message": "a gift for my mum who likes tea " * 20}, headers={"X-API-Key": KEY})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(self.c.get("/health").status_code, 200)

    def test_the_middleware_itself_enforces_the_configured_limit(self):
        from fastapi import FastAPI
        app = FastAPI()
        app.add_middleware(self.api.BodySizeLimit, max_bytes=100)

        @app.post("/echo")
        async def echo(request: __import__("fastapi").Request):
            return {"n": len(await request.body())}

        c = self.TC(app)
        self.assertEqual(c.post("/echo", content=b"x" * 100).json(), {"n": 100})
        self.assertEqual(c.post("/echo", content=b"x" * 101).status_code, 413)
        self.assertEqual(c.get("/echo").status_code, 405)  # reads are not inspected


class SubprocessConfigTests(unittest.TestCase):
    """Settings that are decided when the API module is imported are checked in fresh interpreters."""

    SCRIPT = r'''
import json, os, sys, tempfile
sys.path.insert(0, ".")
os.environ["GIFTBRO_API_KEYS"] = "audit-api-key-0123456789abcdef"
os.environ["GIFTBRO_SESSION_SECRET"] = "audit-secret-0123456789abcdef-giftbro-xx-strong"
os.environ["GIFTBRO_LLM"] = "0"
os.environ["GIFTBRO_ACCOUNTS_DB"] = os.path.join(tempfile.mkdtemp(), "p.db")
import api
from fastapi.testclient import TestClient
c = TestClient(api.app, raise_server_exceptions=False)
out = {"docs": [c.get(p).status_code for p in ("/docs", "/redoc", "/openapi.json")],
       "hsts": c.get("/health").headers.get("strict-transport-security")}
for origin in ("https://app.example", "https://evil.example", "null"):
    r = c.options("/discover/providers", headers={"Origin": origin, "Access-Control-Request-Method": "GET"})
    out["preflight " + origin] = [r.status_code, r.headers.get("access-control-allow-origin"), r.headers.get("access-control-allow-credentials")]
r = c.get("/health", headers={"Origin": "https://evil.example"})
out["evil simple"] = r.headers.get("access-control-allow-origin")
print("RESULT" + json.dumps(out))
'''

    def run_with(self, **env):
        e = {k: v for k, v in os.environ.items() if not k.startswith("GIFTBRO_")}
        e.update(env)
        p = subprocess.run([sys.executable, "-c", self.SCRIPT], cwd=str(ROOT), env=e, capture_output=True, text=True, timeout=120)
        line = [l for l in p.stdout.splitlines() if l.startswith("RESULT")]
        self.assertTrue(line, p.stderr[-600:])
        return json.loads(line[0][6:])

    def test_production_hides_the_docs_and_sends_hsts_only_when_https_is_declared(self):
        prod = self.run_with(GIFTBRO_ENV="production", GIFTBRO_HTTPS="1")
        self.assertEqual(prod["docs"], [404, 404, 404])
        self.assertEqual(prod["hsts"], "max-age=31536000; includeSubDomains")
        no_https = self.run_with(GIFTBRO_ENV="production")
        self.assertIsNone(no_https["hsts"])
        dev = self.run_with(GIFTBRO_ENV="development")
        self.assertEqual(dev["docs"], [200, 200, 200])  # development convenience only
        self.assertIsNone(dev["hsts"])  # never HSTS on local HTTP

    def test_production_refuses_to_start_without_a_real_session_secret(self):
        e = {k: v for k, v in os.environ.items() if not k.startswith("GIFTBRO_")}
        e.update({"GIFTBRO_ENV": "production", "GIFTBRO_API_KEYS": "audit-api-key-0123456789abcdef"})
        p = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0,'.'); import api"], cwd=str(ROOT), env=e, capture_output=True, text=True, timeout=120)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("GIFTBRO_SESSION_SECRET", p.stderr)

    def test_cors_is_closed_by_default_explicit_when_configured_and_never_reflects_or_wildcards(self):
        none = self.run_with(GIFTBRO_ENV="development")
        for k in ("preflight https://app.example", "preflight https://evil.example", "preflight null"):
            self.assertIsNone(none[k][1], k)  # no CORS at all unless origins are configured
        cfg = self.run_with(GIFTBRO_ENV="development", GIFTBRO_CORS_ORIGINS="https://app.example, *")
        self.assertEqual(cfg["preflight https://app.example"][:2], [200, "https://app.example"])
        self.assertIsNone(cfg["preflight https://evil.example"][1])  # not reflected
        self.assertIsNone(cfg["preflight null"][1])
        self.assertIsNone(cfg["evil simple"])
        for k in ("preflight https://app.example",):
            self.assertIsNone(cfg[k][2])  # credentials are never allowed cross-origin


class PasswordHashTests(AppCase):
    def test_the_real_hasher_is_argon2id_with_strong_parameters_and_unique_salts(self):
        h1, h2 = _REAL.hash(PW), _REAL.hash(PW)
        for h in (h1, h2):
            self.assertTrue(h.startswith("$argon2id$v=19$"))
            m = re.search(r"m=(\d+),t=(\d+),p=(\d+)", h)
            self.assertGreaterEqual(int(m.group(1)), 19456)  # OWASP minimum memory (KiB)
            self.assertGreaterEqual(int(m.group(2)), 2)
        self.assertNotEqual(h1, h2)  # different random salt each time
        self.assertNotEqual(h1.split("$")[-2], h2.split("$")[-2])
        self.assertTrue(_REAL.verify(h1, PW))
        self.assertFalse(security.verify_password(h1, PW + "x"))
        self.assertFalse(security.verify_password("not-a-hash", PW))

    def test_password_length_limits_and_policy(self):
        self.assertIsNotNone(security.password_policy_error("short1A"))
        self.assertIsNotNone(security.password_policy_error("A" * 129 + "a1"))
        self.assertIsNone(security.password_policy_error(PW))

    def test_no_password_or_hash_ever_leaves_through_the_api_or_the_database_in_plain_text(self):
        u = self.signup("hash@example.com")
        blob = self.db.read_bytes()
        self.assertNotIn(PW.encode(), blob)
        self.assertRegex(q(self.db, "SELECT password_hash FROM users")[0][0], r"^\$argon2id\$")
        for path in ("/auth/me", "/dashboard", "/account/export"):
            r = self.c.get(path, headers=self.H(u))
            self.assertNotRegex(r.text, r"argon2|password_hash|token_hash")


class EnvironmentExposureTests(unittest.TestCase):
    def read(self, rel):
        return (ROOT / rel).read_text(encoding="utf-8", errors="ignore")

    def test_env_example_files_contain_placeholders_only(self):
        for rel in (".env.example", "frontend/.env.example"):
            for line in self.read(rel).splitlines():
                m = re.match(r"\s*([A-Z0-9_]*(KEY|SECRET|TOKEN|PASSWORD|HASH)[A-Z0-9_]*)\s*=\s*(\S*)", line)
                if m and m.group(3):
                    self.assertRegex(m.group(3).strip("'\""), r"^(your-[a-z-]+|<.*>|changeme|\d{1,6}|)$", f"{rel}: {m.group(1)} looks like a real value")  # empty, placeholder, or a plain number (e.g. minutes)

    def test_no_secret_is_exposed_to_the_browser_through_next_public_variables(self):
        hits = []
        for p in list((ROOT / "frontend").rglob("*.ts*")) + list((ROOT / "frontend").rglob("*.mjs")):
            if "node_modules" in p.parts or ".next" in p.parts:
                continue
            if "NEXT_PUBLIC_" in p.read_text(encoding="utf-8", errors="ignore"):
                hits.append(str(p.relative_to(ROOT)))
        self.assertEqual(hits, [])
        for rel in (".env.example", "frontend/.env.example"):
            self.assertNotIn("NEXT_PUBLIC_", self.read(rel))

    def test_secrets_and_databases_are_git_ignored(self):
        p = subprocess.run(["git", "check-ignore", ".env", "frontend/.env.local", "giftbro.db", "giftbro_accounts.db", "giftbro_accounts.db.bak-20260101-v1",
                            "server-key.pem", "x.crt"], cwd=str(ROOT), capture_output=True, text=True)
        self.assertEqual(sorted(p.stdout.split()), sorted([".env", "frontend/.env.local", "giftbro.db", "giftbro_accounts.db", "giftbro_accounts.db.bak-20260101-v1", "server-key.pem", "x.crt"]))
        tracked = subprocess.run(["git", "ls-files"], cwd=str(ROOT), capture_output=True, text=True).stdout.split()
        self.assertEqual([f for f in tracked if re.search(r"(^|/)\.env($|\.local)|\.db$|\.pem$|\.key$", f)], [])

    def test_no_secret_value_from_the_real_env_files_appears_in_any_tracked_or_untracked_source_file(self):
        vals = []
        for rel in (".env", "frontend/.env.local"):
            f = ROOT / rel
            if not f.exists():
                continue
            for line in f.read_text(encoding="utf-8", errors="ignore").splitlines():
                if "=" in line and not line.lstrip().startswith("#"):
                    k, v = line.split("=", 1)
                    if re.search(r"KEY|SECRET|TOKEN|PASSWORD|HASH", k):
                        vals += [x.strip().strip("\"'") for x in v.split(",") if len(x.strip().strip("\"'")) >= 12]
        files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=str(ROOT), capture_output=True, text=True).stdout.split("\n")
        bad = []
        for rel in filter(None, files):
            try:
                t = (ROOT / rel).read_bytes().decode("utf-8", "ignore")
            except OSError:
                continue
            if any(v in t for v in vals):
                bad.append(rel)  # file name only; the value is never printed
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
