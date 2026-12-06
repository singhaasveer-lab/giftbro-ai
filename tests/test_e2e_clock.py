"""The test-only rate-limit clock used by the end-to-end tests: it must be unreachable in production, and it must not change any limit.

Each scenario runs in a separate Python process, because the harness patches how the rate-limit store is built.
Run: python -m unittest tests.test_e2e_clock -v   (no network, no Gemini)
"""
import ast
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOKEN = "e2e-clock-token-0123456789"
BASE_ENV = {"GIFTBRO_API_KEYS": "test-key-0123456789abcdef", "GIFTBRO_SESSION_SECRET": "test-session-secret-0123456789abcdef-giftbro",
            "GIFTBRO_LLM": "0", "GIFTBRO_ENV": "development"}

SCENARIO = r'''
import json, sys
from fastapi.testclient import TestClient
import tests.support.e2e_clock_api as h
from ratelimit import get_config
from ratelimit.identity import SESSION_HEADER, sign_session
cfg = get_config()
head = {"X-API-Key": "test-key-0123456789abcdef", SESSION_HEADER: sign_session(cfg.session_secret, "A" * 22)}
c = TestClient(h.app, client=("127.0.0.1", 50000))
out = {}
start = lambda: c.post("/discover/conversations", json={}, headers=head)
out["first"] = [start().status_code for _ in range(2)]
r = start(); out["refused"] = r.status_code; wait = int(r.headers["retry-after"]); out["wait"] = wait
adv = lambda s, token="e2e-clock-token-0123456789", client=c: client.post("/__test__/clock/advance", json={"seconds": s}, headers={"x-test-clock-token": token}).status_code
out["bad_token"] = adv(10_000, "wrong-token-wrong-token")
out["no_token"] = c.post("/__test__/clock/advance", json={"seconds": 10_000}).status_code
out["remote"] = adv(10_000, client=TestClient(h.app, client=("203.0.113.9", 4444)))
out["backwards"] = adv(-5)
out["after_rejected_attempts"] = start().status_code
out["advance_short"] = adv(wait - 5)
r = start(); out["still_refused"] = r.status_code; out["wait_left"] = int(r.headers["retry-after"])
adv(out["wait_left"]); out["allowed_again"] = start().status_code
out["limits"] = [cfg.new_conversations, cfg.new_conversations_window]
print("RESULT " + json.dumps(out))
'''


def run(code, **env):
    full = {k: v for k, v in os.environ.items() if not k.startswith("GIFTBRO_")}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        full.update(BASE_ENV, GIFTBRO_ACCOUNTS_DB=str(Path(tmp) / "a.db"), GIFTBRO_LEGACY_DB=str(Path(tmp) / "none.db"), PYTHONIOENCODING="utf-8")
        for k, v in env.items():
            full.pop(k, None) if v is None else full.update({k: v})
        return subprocess.run([sys.executable, "-X", "utf8", "-c", code], cwd=ROOT, env=full, capture_output=True, text=True, timeout=120)


class HarnessGuards(unittest.TestCase):
    def test_refuses_to_load_without_every_guard(self):
        good = {"GIFTBRO_E2E_CLOCK": "1", "GIFTBRO_E2E_CLOCK_TOKEN": TOKEN}
        for label, env in {
            "production": {**good, "GIFTBRO_ENV": "production"},
            "environment unset": {**good, "GIFTBRO_ENV": None},
            "flag missing": {"GIFTBRO_E2E_CLOCK_TOKEN": TOKEN},
            "token missing": {"GIFTBRO_E2E_CLOCK": "1"},
            "token too short": {"GIFTBRO_E2E_CLOCK": "1", "GIFTBRO_E2E_CLOCK_TOKEN": "short"},
        }.items():
            r = run("import tests.support.e2e_clock_api", **env)
            self.assertNotEqual(r.returncode, 0, label)
            self.assertIn("isolated end-to-end tests only", r.stderr, label)

    def test_the_production_app_has_no_clock_route_even_with_the_variables_set(self):
        r = run("import api; print('ROUTES', [getattr(x, 'path', '') for x in api.app.routes if '__test__' in getattr(x, 'path', '')]); "
                "from ratelimit import get_store; import time; print('REAL', get_store()._clock is time.monotonic)",
                GIFTBRO_E2E_CLOCK="1", GIFTBRO_E2E_CLOCK_TOKEN=TOKEN)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ROUTES []", r.stdout)
        self.assertIn("REAL True", r.stdout)

    def test_no_production_module_imports_the_test_support(self):
        skip = {"tests", "venv", ".venv", "frontend", "node_modules", "design-reference"}
        offenders = []
        for path in ROOT.rglob("*.py"):
            if skip & set(path.relative_to(ROOT).parts):
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
                names = [node.module or ""] if isinstance(node, ast.ImportFrom) else [a.name for a in node.names] if isinstance(node, ast.Import) else []
                offenders += [str(path) for n in names if n == "tests" or n.startswith("tests.")]
        self.assertEqual(offenders, [])


class HarnessBehaviour(unittest.TestCase):
    def test_same_limits_and_only_time_moves_forward_for_the_token_holder_on_loopback(self):
        r = run(SCENARIO, GIFTBRO_E2E_CLOCK="1", GIFTBRO_E2E_CLOCK_TOKEN=TOKEN, GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS="2",
                GIFTBRO_LIMIT_SESSION_NEW_CONVERSATIONS_WINDOW_SECONDS="600")
        self.assertEqual(r.returncode, 0, r.stderr[-3000:])
        out = json.loads(next(line for line in r.stdout.splitlines() if line.startswith("RESULT "))[7:])
        self.assertEqual((out["first"], out["refused"]), ([200, 200], 429))
        self.assertTrue(590 <= out["wait"] <= 601, out["wait"])
        self.assertEqual((out["bad_token"], out["no_token"], out["remote"], out["backwards"]), (404, 404, 404, 422))
        self.assertEqual(out["after_rejected_attempts"], 429)  # none of those moved the clock
        self.assertEqual((out["advance_short"], out["still_refused"]), (200, 429))  # not a second early
        self.assertTrue(1 <= out["wait_left"] <= 6, out["wait_left"])
        self.assertEqual(out["allowed_again"], 200)  # exactly when Retry-After said
        self.assertEqual(out["limits"], [2, 600])  # the configured limits are what the production code reads


if __name__ == "__main__":
    unittest.main()
