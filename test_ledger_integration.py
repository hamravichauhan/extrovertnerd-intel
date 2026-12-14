"""
Integration & Safety Regression Tests for mounting Tech Promise Ledger (/ledger)
inside ExtrovertNerd without touching ExtrovertNerd routes, databases, or security headers.
"""

import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient

import api
import ledger_bridge


class TestExtrovertNerdLedgerIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(api.app)

    def test_01_extrovertnerd_core_and_intel_tab_intact(self):
        r_health = self.client.get("/api/v1/health")
        self.assertEqual(r_health.status_code, 200)
        self.assertEqual(r_health.json()["status"], "healthy")

        r_home = self.client.get("/")
        self.assertEqual(r_home.status_code, 200)
        self.assertIn('href="/ledger"', r_home.text)

        r_intel = self.client.get("/intel")
        self.assertEqual(r_intel.status_code, 200)
        self.assertIn("Vendor Promise Ledger", r_intel.text)
        self.assertIn("loadLedgerIntelPanel", r_intel.text)

    def test_02_ledger_fails_isolated_503_without_breaking_extrovertnerd(self):
        with patch("ledger_bridge.ensure_ledger_started", return_value=False):
            r_led = self.client.get("/ledger/")
            self.assertEqual(r_led.status_code, 503)
            # Core ExtrovertNerd must stay 200 OK even when Ledger backend is unavailable
            self.assertEqual(self.client.get("/api/v1/health").status_code, 200)

    def test_03_proxy_preserves_subpath_prefix_and_embed_csp(self):
        captured = {}

        class _FakeUpstream:
            status_code = 200
            content = b"<html><body>Embed Card</body></html>"
            headers = {
                "content-type": "text/html; charset=utf-8",
                "content-security-policy": "object-src 'none'; base-uri 'self'; frame-ancestors *",
            }

        def fake_request(method, url, headers=None, **_kwargs):
            captured["method"] = method
            captured["url"] = url
            captured["prefix"] = (headers or {}).get("X-Forwarded-Prefix")
            return _FakeUpstream()

        with patch("ledger_bridge.ensure_ledger_started", return_value=True), patch("ledger_bridge.requests.request", side_effect=fake_request):
            r = self.client.get("/ledger/embed/claim/59")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(captured["prefix"], "/ledger")
            self.assertTrue(captured["url"].endswith("/embed/claim/59"))
            self.assertNotIn("X-Frame-Options", r.headers)
            self.assertIn("frame-ancestors *", r.headers.get("Content-Security-Policy", ""))


if __name__ == "__main__":
    unittest.main()
