"""
Comprehensive Verification Suite:
1. Web SaaS Portal (templates/index.html + GET /) with zero emojis and PDF dossier links.
2. Direct PDF Memorandum Download (GET /api/v1/stories/{story_id}/pdf).
3. Stripe Checkout Session Creation (POST /api/v1/billing/checkout) in sandbox & mocked live mode.
4. Stripe Webhook Handling (POST /api/v1/billing/webhook) activating/deactivating Pro tier in user_subscriptions.
5. Email Newsletter Dispatcher (Resend, Mailgun, Beehiiv, Webhook, and ready_offline fallback) + syndication_engine wiring.
6. LinkedIn 3-Step Native PDF Document Upload Flow (registerUpload + binary PUT + ugcPosts).
7. Production Deployment Readiness artifacts (Procfile, Dockerfile, docker-compose.yml, run_production.py).
8. Strict ZERO EMOJIS and ZERO FORBIDDEN KEYWORD enforcement across all new/updated files.
"""

import atexit
import os
import re
import json
import hmac
import hashlib
import time
import shutil
import tempfile
import unittest
from unittest.mock import patch, MagicMock

_TMP_SAAS_DIR = tempfile.mkdtemp(prefix="en_saas_test_")
os.environ.setdefault("EXTROVERTNERD_DATA_DIR", _TMP_SAAS_DIR)
atexit.register(shutil.rmtree, _TMP_SAAS_DIR, True)
os.environ.setdefault("PORTAL_SESSION_SECRET", "saas_suite_portal_session_secret_0123456789")
os.environ.setdefault("ADMIN_API_KEY", "saas_suite_admin_secret_0123456789")
os.environ.setdefault("LOCAL_TEST_MODE", "true")

from fastapi.testclient import TestClient

from api import app
from auth_manager import generate_new_api_key
from vault import init_vault, get_db_connection
from platforms.telegram_pro.subscription_engine import (
    init_subscription_db,
    get_user_subscription,
    get_subscription_by_email_or_customer,
    link_telegram_to_email,
    generate_telegram_link_code,
    build_paywall_keyboard,
)
from platforms.telegram_pro.threshold_pager import (
    add_watch_keyword,
    remove_watch_keyword,
    list_watch_keywords,
    story_matches_watchlist,
)
from platforms.newsletter.dispatcher import dispatch_newsletter_edition
from platforms.linkedin.dispatcher import dispatch_linkedin_deck_and_post
from platforms.slack.dispatcher import dispatch_slack_briefing
from syndication_engine import run_multi_platform_syndication
from alpha_tracker import record_pre_viral_signal, confirm_mainstream_pickup, get_investor_metrics

EMOJI_PATTERN = re.compile(r'[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]')
FORBIDDEN_KEYWORD = "".join(["anti", "gravity"])
BASE_DIR = os.path.dirname(os.path.abspath(__file__))


_TEST_FREE_KEY = ""
_TEST_PRO_KEY = ""
_TEST_ADMIN_KEY = ""


def _post_stripe_webhook(client, payload: dict, secret: str = "whsec_saas_suite_secret"):
    raw = json.dumps(payload).encode("utf-8")
    ts = int(time.time())
    sig = hmac.new(secret.encode("utf-8"), f"{ts}.{raw.decode('utf-8')}".encode("utf-8"), hashlib.sha256).hexdigest()
    with patch.dict(os.environ, {"STRIPE_WEBHOOK_SECRET": secret}, clear=False):
        return client.post("/api/v1/billing/webhook", content=raw, headers={"Stripe-Signature": f"t={ts},v1={sig}"})


class TestSaaSAndDispatchers(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        global _TEST_FREE_KEY, _TEST_PRO_KEY, _TEST_ADMIN_KEY
        init_vault()
        init_subscription_db()
        _TEST_FREE_KEY = generate_new_api_key(tier="free", owner="saas_free@extrovertnerd.com")["api_key"]
        _TEST_PRO_KEY = generate_new_api_key(tier="pro", owner="saas_pro@extrovertnerd.com")["api_key"]
        _TEST_ADMIN_KEY = generate_new_api_key(tier="admin", owner="saas_admin@extrovertnerd.com")["api_key"]
        cls.client = TestClient(app)
        cls.test_story_id = f"saas_test_story_{int(time.time() * 1000)}"
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("DELETE FROM stories WHERE id LIKE 'saas_test_story_%' OR link = 'https://extrovertnerd.com/wse4'")
        cur.execute("""
            INSERT OR REPLACE INTO stories (
                id, title, summary, link, source, category, virality_score,
                harvested_at, tier, why_it_matters, metrics, key_quotes, executive_impact
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            cls.test_story_id,
            "Cerebras Launches WSE-4 Wafer-Scale Inference Cluster",
            "New wafer-scale architecture delivers 2,400 tokens/sec for frontier reasoning models.",
            "https://extrovertnerd.com/wse4",
            "ExtrovertNerd Wire",
            "AI_RESEARCH",
            99,
            time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "TOP_10",
            "Reduces inference latency by 6x for enterprise AI deployments.",
            json.dumps(["$29M", "2,400 tok/s", "900,000 cores"]),
            json.dumps(["Inference speed is now the primary bottleneck for agentic systems."]),
            json.dumps({"engineering": "Migrate high-throughput inference endpoints."})
        ))
        conn.commit()
        conn.close()
        import api as _api
        from vault import invalidate_vault_stats_cache
        _api._PUBLIC_FEED_CACHE.clear()
        invalidate_vault_stats_cache()

    def test_01_web_saas_portal_and_zero_emojis(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        html = res.text
        self.assertIn("ExtrovertNerd Tech Intelligence", html)
        self.assertIn("Developing Story Arcs", html)
        self.assertIn("/api/v1/billing/checkout", html)
        self.assertIn(f"/api/v1/stories/{self.test_story_id}/pdf", html)
        self.assertEqual(EMOJI_PATTERN.findall(html), [], "Web portal HTML must contain zero emojis")
        self.assertNotIn(FORBIDDEN_KEYWORD, html.lower())

    def test_02_direct_pdf_dossier_download(self):
        from vault import get_db_connection
        conn = get_db_connection()
        conn.execute("DROP TABLE IF EXISTS free_pdf_daily_usage")
        conn.commit()
        conn.close()

        # First unauthenticated PDF request of the day succeeds (1 free PDF/day)
        res_free_1 = self.client.get(f"/api/v1/stories/{self.test_story_id}/pdf")
        self.assertEqual(res_free_1.status_code, 200)
        self.assertEqual(res_free_1.headers.get("content-type"), "application/pdf")

        # Second unauthenticated PDF request on the same day must be gated (403)
        res_free_2 = self.client.get(f"/api/v1/stories/{self.test_story_id}/pdf")
        self.assertEqual(res_free_2.status_code, 403)

        # Pro API Key unlocks unlimited direct PDF downloads
        res = self.client.get(
            f"/api/v1/stories/{self.test_story_id}/pdf",
            headers={"X-API-Key": _TEST_PRO_KEY}
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers.get("content-type"), "application/pdf")
        self.assertTrue(res.content.startswith(b"%PDF"), "Response must be a valid PDF binary")

        res_404 = self.client.get(
            "/api/v1/stories/nonexistent_story_999999/pdf",
            headers={"X-API-Key": _TEST_PRO_KEY}
        )
        self.assertEqual(res_404.status_code, 404)

    def test_03_stripe_checkout_sandbox_and_live_mock(self):
        # Sandbox mode when STRIPE_SECRET_KEY is unset
        with patch.dict(os.environ, {"STRIPE_SECRET_KEY": ""}, clear=False):
            res = self.client.post("/api/v1/billing/checkout", json={"email": "founder@extrovertnerd.com"})
            self.assertEqual(res.status_code, 200)
            data = res.json()
            self.assertEqual(data["status"], "sandbox_offline")
            self.assertFalse(data["has_credentials"])

        # Live mocked mode when STRIPE_SECRET_KEY is set
        mock_session = MagicMock()
        mock_session.id = "cs_test_12345"
        mock_session.url = "https://checkout.stripe.com/pay/cs_test_12345"
        with patch.dict(os.environ, {"STRIPE_SECRET_KEY": "sk_test_mock_key"}, clear=False):
            with patch("api.stripe.checkout.Session.create", return_value=mock_session) as mock_create:
                res = self.client.post(
                    "/api/v1/billing/checkout",
                    json={"email": "vip@extrovertnerd.com", "telegram_user_id": 77889900}
                )
                self.assertEqual(res.status_code, 200)
                data = res.json()
                self.assertEqual(data["status"], "created")
                self.assertEqual(data["checkout_url"], "https://checkout.stripe.com/pay/cs_test_12345")
                mock_create.assert_called_once()

    def test_04_stripe_webhook_activation_and_cancellation(self):
        tg_uid = 887766554
        cust_id = f"cus_test_{int(time.time())}"
        checkout_event = {
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "customer": cust_id,
                    "customer_email": "pro_tg@extrovertnerd.com",
                    "subscription": "sub_test_abc",
                    "client_reference_id": str(tg_uid),
                    "metadata": {"telegram_user_id": str(tg_uid), "email": "pro_tg@extrovertnerd.com"}
                }
            }
        }
        res = _post_stripe_webhook(self.client, checkout_event)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["tier"], "pro")

        sub = get_user_subscription(tg_uid)
        self.assertTrue(sub["is_pro"])
        self.assertEqual(sub["tier"], "pro")

        # Web-only subscriber (email only, no telegram_user_id)
        web_cust_id = f"cus_web_{int(time.time())}"
        web_email = "webonly@extrovertnerd.com"
        web_event = {
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "customer": web_cust_id,
                    "customer_email": web_email,
                    "subscription": "sub_web_123",
                    "metadata": {"email": web_email}
                }
            }
        }
        res_web = _post_stripe_webhook(self.client, web_event)
        self.assertEqual(res_web.status_code, 200)
        self.assertEqual(res_web.json()["tier"], "pro")

        web_sub = get_subscription_by_email_or_customer(email=web_email)
        self.assertIsNotNone(web_sub)
        self.assertTrue(web_sub["is_pro"])

        # Cancellation webhook downgrades subscriber
        cancel_event = {
            "type": "customer.subscription.deleted",
            "data": {"object": {"customer": web_cust_id}}
        }
        res_del = _post_stripe_webhook(self.client, cancel_event)
        self.assertEqual(res_del.status_code, 200)
        self.assertTrue(res_del.json()["deactivated"])

        web_sub_after = get_subscription_by_email_or_customer(stripe_customer_id=web_cust_id)
        self.assertEqual(web_sub_after["tier"], "free")
        self.assertFalse(web_sub_after["is_pro"])

        # Invalid signature rejected when STRIPE_WEBHOOK_SECRET is configured
        with patch.dict(os.environ, {"STRIPE_WEBHOOK_SECRET": "whsec_test_secret"}, clear=False):
            res_bad = self.client.post(
                "/api/v1/billing/webhook",
                json=checkout_event,
                headers={"Stripe-Signature": "t=123,v1=invalid"}
            )
            self.assertEqual(res_bad.status_code, 400)

    def test_05_newsletter_dispatcher_providers_and_syndication_wiring(self):
        # 1. Offline fallback
        with patch.dict(os.environ, {
            "BEEHIIV_API_KEY": "",
            "BEEHIIV_PUBLICATION_ID": "",
            "NEWSLETTER_WEBHOOK_URL": "",
            "RESEND_API_KEY": "",
            "MAILGUN_API_KEY": "",
            "MAILGUN_DOMAIN": ""
        }, clear=False):
            res = dispatch_newsletter_edition("Test Subject", "<h1>Brief</h1>", recipients=["a@b.com"])
            self.assertEqual(res["status"], "ready_offline")
            self.assertFalse(res["has_credentials"])

        # 2. Resend API mocked
        mock_resp = MagicMock(status_code=200)
        mock_resp.json.return_value = {"id": "resend_msg_001"}
        with patch.dict(os.environ, {
            "BEEHIIV_API_KEY": "",
            "NEWSLETTER_WEBHOOK_URL": "",
            "RESEND_API_KEY": "re_test_123",
            "MAILGUN_API_KEY": ""
        }, clear=False):
            with patch("platforms.newsletter.dispatcher.requests.post", return_value=mock_resp) as m_post:
                res = dispatch_newsletter_edition("Resend Edition", "<p>Body</p>", recipients=["reader@extrovertnerd.com"])
                self.assertEqual(res["status"], "published")
                self.assertEqual(res["provider"], "resend")
                self.assertEqual(res["email_id"], "resend_msg_001")
                m_post.assert_called_once()

        # 3. Mailgun API mocked
        mock_mg = MagicMock(status_code=200)
        mock_mg.json.return_value = {"id": "<mg_001@mg.extrovertnerd.com>"}
        with patch.dict(os.environ, {
            "BEEHIIV_API_KEY": "",
            "NEWSLETTER_WEBHOOK_URL": "",
            "RESEND_API_KEY": "",
            "MAILGUN_API_KEY": "key-test-mg",
            "MAILGUN_DOMAIN": "mg.extrovertnerd.com"
        }, clear=False):
            with patch("platforms.newsletter.dispatcher.requests.post", return_value=mock_mg) as m_post:
                res = dispatch_newsletter_edition("Mailgun Edition", "<p>Body</p>", recipients=["reader@extrovertnerd.com"])
                self.assertEqual(res["status"], "published")
                self.assertEqual(res["provider"], "mailgun")
                m_post.assert_called_once()

        # 4. Syndication engine wiring invokes newsletter dispatcher
        with patch("syndication_engine.dispatch_newsletter_edition", return_value={
            "status": "published", "provider": "resend", "has_credentials": True
        }) as mock_nl_dispatch:
            sample = [{
                "id": self.test_story_id,
                "title": "Cerebras Launches WSE-4",
                "category": "AI_RESEARCH",
                "summary": "Fast inference.",
                "why_it_matters": "6x faster.",
                "virality_score": 97,
                "source": "Wire",
                "link": "https://extrovertnerd.com",
                "metrics": ["2,400 tok/s"],
                "key_quotes": ["Speed matters."]
            }]
            manifest = run_multi_platform_syndication(stories=sample, date_display="26 NOV 2026")
            mock_nl_dispatch.assert_called_once()
            self.assertEqual(manifest["platforms"]["newsletter"]["status"], "published")
            self.assertEqual(manifest["platforms"]["newsletter"]["provider"], "resend")

    def test_06_linkedin_3step_pdf_upload_and_offline_fallback(self):
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp_pdf:
            tmp_pdf.write(b"%PDF-1.4 dummy deck content")
            pdf_path = tmp_pdf.name

        try:
            # Offline fallback
            with patch.dict(os.environ, {"LINKEDIN_ACCESS_TOKEN": "", "LINKEDIN_ORG_URN": "", "LINKEDIN_PERSON_URN": ""}, clear=False):
                res_off = dispatch_linkedin_deck_and_post(pdf_path, "Executive post")
                self.assertEqual(res_off["status"], "ready_offline")

            # Live 3-step upload (registerUpload -> PUT binary -> ugcPosts)
            reg_resp = MagicMock(status_code=200)
            reg_resp.json.return_value = {
                "value": {
                    "asset": "urn:li:digitalmediaAsset:D4E06AQTestAsset",
                    "uploadMechanism": {
                        "com.linkedin.digitalmedia.uploading.MediaUploadHttpRequest": {
                            "uploadUrl": "https://api.linkedin.com/mediaUpload/D4E06AQTestAsset"
                        }
                    }
                }
            }
            put_resp = MagicMock(status_code=201)
            ugc_resp = MagicMock(status_code=201)
            ugc_resp.json.return_value = {"id": "urn:li:share:999888777"}

            with patch.dict(os.environ, {
                "LINKEDIN_ACCESS_TOKEN": "li_test_token",
                "LINKEDIN_ORG_URN": "urn:li:organization:123456"
            }, clear=False):
                with patch("platforms.linkedin.dispatcher.requests.post", side_effect=[reg_resp, ugc_resp]) as m_post, \
                     patch("platforms.linkedin.dispatcher.requests.put", return_value=put_resp) as m_put:
                    res_live = dispatch_linkedin_deck_and_post(pdf_path, "ExtrovertNerd Deck Post")
                    self.assertEqual(res_live["status"], "published")
                    self.assertTrue(res_live["document_attached"])
                    self.assertEqual(res_live["asset_urn"], "urn:li:digitalmediaAsset:D4E06AQTestAsset")
                    self.assertEqual(res_live["post_id"], "urn:li:share:999888777")
                    self.assertEqual(m_post.call_count, 2)
                    m_put.assert_called_once()
                    # Verify ugcPosts payload attached NATIVE_DOCUMENT
                    ugc_payload = m_post.call_args_list[1].kwargs["json"]
                    share_content = ugc_payload["specificContent"]["com.linkedin.ugc.ShareContent"]
                    self.assertEqual(share_content["shareMediaCategory"], "NATIVE_DOCUMENT")
                    self.assertEqual(share_content["media"][0]["media"], "urn:li:digitalmediaAsset:D4E06AQTestAsset")
        finally:
            if os.path.exists(pdf_path):
                os.remove(pdf_path)

    def test_07_production_readiness_files_and_constraints(self):
        required_files = [
            "Procfile",
            "Dockerfile",
            "docker-compose.yml",
            "run_production.py",
            "templates/index.html",
            "api.py",
            "platforms/newsletter/dispatcher.py",
            "platforms/linkedin/dispatcher.py",
            "platforms/telegram_pro/subscription_engine.py",
            "platforms/telegram_pro/terminal_features.py",
            "platforms/slack/dispatcher.py",
            "syndication_engine.py",
            "bot_service.py",
            "agency_engine.py",
            "alpha_tracker.py",
            "webhook_engine.py",
        ]
        for rel_path in required_files:
            full_path = os.path.join(BASE_DIR, rel_path)
            self.assertTrue(os.path.exists(full_path), f"Missing required file: {rel_path}")
            with open(full_path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertEqual(EMOJI_PATTERN.findall(content), [], f"Emoji found in {rel_path}")
            self.assertNotIn(FORBIDDEN_KEYWORD, content.lower(), f"Forbidden keyword found in {rel_path}")

    def test_08_fts5_search_and_wal_mode(self):
        conn = get_db_connection()
        mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        conn.close()
        self.assertEqual(str(mode).lower(), "wal")

        res = self.client.get("/api/v1/search?q=Cerebras&limit=5", headers={"X-API-Key": _TEST_PRO_KEY})
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertGreaterEqual(data["count"], 1)
        self.assertTrue(any("Cerebras" in r["title"] for r in data["results"]))

    def test_09_magic_link_auth_pager_api_key_and_billing_portal(self):
        pro_email = f"portal_pro_{int(time.time())}@extrovertnerd.com"
        cust_id = f"cus_portal_{int(time.time())}"
        # Activate Pro via Stripe webhook
        _post_stripe_webhook(self.client, {
            "type": "checkout.session.completed",
            "data": {"object": {"customer": cust_id, "customer_email": pro_email, "subscription": "sub_p1", "metadata": {"email": pro_email}}}
        })

        # Request magic link (only returned in response when ALLOW_DEV_MAGIC_LINK=true & ENV!=production)
        with patch.dict(os.environ, {"ALLOW_DEV_MAGIC_LINK": "true", "ENV": "dev"}, clear=False):
            res_ml = self.client.post("/api/v1/auth/magic-link", json={"email": pro_email})
        self.assertEqual(res_ml.status_code, 200)
        magic_url = res_ml.json().get("magic_link", "")
        self.assertIn("/api/v1/auth/verify?token=", magic_url)
        token = magic_url.split("token=")[1]

        # Verify magic link (sets HttpOnly en_session cookie)
        res_ver = self.client.get(f"/api/v1/auth/verify?token={token}", headers={"Accept": "application/json"})
        self.assertEqual(res_ver.status_code, 200)
        self.assertEqual(res_ver.json()["status"], "authenticated")

        # Check /api/v1/auth/me
        res_me = self.client.get("/api/v1/auth/me")
        self.assertEqual(res_me.status_code, 200)
        self.assertTrue(res_me.json()["authenticated"])
        self.assertTrue(res_me.json()["is_pro"])

        # Pro session unlocks PDF download without X-API-Key, but Pager/API-Key require Ultra
        res_pdf = self.client.get(f"/api/v1/stories/{self.test_story_id}/pdf")
        self.assertEqual(res_pdf.status_code, 200)
        self.assertTrue(res_pdf.content.startswith(b"%PDF"))

        res_pager_pro = self.client.post("/api/v1/portal/pager", json={"min_deal_millions": 100})
        self.assertEqual(res_pager_pro.status_code, 403)

        # Upgrade subscriber to Ultra ($79/mo)
        from platforms.telegram_pro.subscription_engine import activate_stripe_subscription
        activate_stripe_subscription(
            user_id=None,
            email=pro_email,
            stripe_customer_id="cus_portal_test_001",
            stripe_subscription_id="sub_portal_test_001",
            tier="ultra",
        )

        # Update & read Pager preferences (Ultra)
        res_pager_set = self.client.post("/api/v1/portal/pager", json={"min_deal_millions": 100, "min_cvss": 9.5, "pager_active": True})
        self.assertEqual(res_pager_set.status_code, 200)
        self.assertEqual(res_pager_set.json()["min_deal_millions"], 100)

        # Provision personal Ultra API key
        res_key = self.client.post("/api/v1/portal/api-key", json={"rotate": False})
        self.assertEqual(res_key.status_code, 200)
        self.assertTrue(res_key.json()["api_key"].startswith("agy_ultra_"))

        # Stripe Billing Portal (sandbox & mocked live)
        with patch.dict(os.environ, {"STRIPE_SECRET_KEY": ""}, clear=False):
            res_bp_off = self.client.post("/api/v1/billing/portal", json={"email": pro_email})
            self.assertEqual(res_bp_off.status_code, 200)
            self.assertEqual(res_bp_off.json()["status"], "sandbox_offline")

        mock_portal = MagicMock(url="https://billing.stripe.com/p/session/test_123")
        with patch.dict(os.environ, {"STRIPE_SECRET_KEY": "sk_test_mock"}, clear=False):
            with patch("api.stripe.billing_portal.Session.create", return_value=mock_portal):
                res_bp_live = self.client.post("/api/v1/billing/portal", json={"email": pro_email})
                self.assertEqual(res_bp_live.status_code, 200)
                self.assertEqual(res_bp_live.json()["portal_url"], "https://billing.stripe.com/p/session/test_123")

        # Logout clears session
        self.client.post("/api/v1/auth/logout")

    def test_10_stripe_telegram_vip_auto_provisioning(self):
        tg_uid = 554433221
        inv_resp = MagicMock(status_code=200)
        inv_resp.json.return_value = {"ok": True, "result": {"invite_link": "https://t.me/+MockVipInvite123"}}
        dm_resp = MagicMock(status_code=200)

        with patch.dict(os.environ, {
            "TELEGRAM_PRO_BOT_TOKEN": "123456:MOCK_BOT_TOKEN",
            "TELEGRAM_VIP_CHANNEL_ID": "-100999888777"
        }, clear=False):
            with patch("platforms.telegram_pro.subscription_engine.requests.post", side_effect=[inv_resp, dm_resp]) as m_tg:
                res = _post_stripe_webhook(self.client, {
                    "type": "checkout.session.completed",
                    "data": {
                        "object": {
                            "customer": "cus_tg_vip_001",
                            "customer_email": "tgvip@extrovertnerd.com",
                            "subscription": "sub_tg_vip",
                            "client_reference_id": str(tg_uid),
                            "metadata": {"telegram_user_id": str(tg_uid), "email": "tgvip@extrovertnerd.com", "tier": "ultra"}
                        }
                    }
                })
                self.assertEqual(res.status_code, 200)
                self.assertTrue(res.json()["vip_provisioned"])
                self.assertEqual(m_tg.call_count, 2)

    def test_11_admin_telemetry_and_security_headers(self):
        res_health = self.client.get("/api/v1/health")
        self.assertEqual(res_health.headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(res_health.headers.get("x-frame-options"), "DENY")

        res_forbidden = self.client.get("/api/v1/telemetry", headers={"X-API-Key": _TEST_FREE_KEY})
        self.assertEqual(res_forbidden.status_code, 403)

        res_admin = self.client.get("/api/v1/telemetry", headers={"X-API-Key": _TEST_ADMIN_KEY})
        self.assertEqual(res_admin.status_code, 200)
        data = res_admin.json()
        self.assertIn("subscriptions", data)
        self.assertGreaterEqual(data["subscriptions"]["pro_active"], 1)
        self.assertIn("investor_metrics", data)
        self.assertIn("pending_approvals", data)

    def test_12_telegram_end_user_upgrades(self):
        # 1. Email-to-Telegram sync (requires 1-time verification code + 1-to-1 binding)
        web_email = f"sync_{int(time.time())}@extrovertnerd.com"
        tg_uid = 445566778
        tg_uid_2 = 445566779
        _post_stripe_webhook(self.client, {
            "type": "checkout.session.completed",
            "data": {"object": {"customer": "cus_sync_1", "customer_email": web_email, "subscription": "sub_s1", "metadata": {"email": web_email}}}
        })
        # Without code -> rejected
        self.assertFalse(link_telegram_to_email(tg_uid, web_email)["linked"])
        # With valid code -> linked
        code1 = generate_telegram_link_code(web_email)
        sync_res = link_telegram_to_email(tg_uid, web_email, link_code=code1)
        self.assertTrue(sync_res["linked"])
        self.assertTrue(get_user_subscription(tg_uid)["is_pro"])
        # Reusing same code -> rejected
        self.assertFalse(link_telegram_to_email(tg_uid_2, web_email, link_code=code1)["linked"])
        # New code -> links tg_uid_2 and revokes tg_uid (1-to-1 binding)
        code2 = generate_telegram_link_code(web_email)
        self.assertTrue(link_telegram_to_email(tg_uid_2, web_email, link_code=code2)["linked"])
        self.assertTrue(get_user_subscription(tg_uid_2)["is_pro"])
        self.assertFalse(get_user_subscription(tg_uid)["is_pro"])

        # 2. Personal Entity Watchlist
        self.assertTrue(add_watch_keyword(tg_uid, "Cerebras"))
        self.assertIn("cerebras", list_watch_keywords(tg_uid))
        self.assertTrue(story_matches_watchlist({"title": "Cerebras launches WSE-4", "summary": ""}, tg_uid))
        self.assertTrue(remove_watch_keyword(tg_uid, "Cerebras"))

        # 3. Configurable PUBLIC_PORTAL_URL in paywall keyboard
        with patch.dict(os.environ, {"PUBLIC_PORTAL_URL": "https://portal.extrovertnerd.io"}, clear=False):
            kb = build_paywall_keyboard(tg_uid)
            self.assertEqual(kb["inline_keyboard"][0][1]["url"], "https://portal.extrovertnerd.io/#pro-upgrade")

    def test_13_agency_workspaces_and_approval_queue(self):
        ws_id = f"agency_test_{int(time.time())}"
        with patch.dict(os.environ, {"ENABLE_AGENCY_ROUTES": "true"}, clear=False):
            res_ws = self.client.post(
                "/api/v1/agency/workspaces",
                json={
                    "workspace_id": ws_id,
                    "brand_name": "Apex Venture Advisory",
                    "require_approval": True
                },
                headers={"X-API-Key": _TEST_ADMIN_KEY}
            )
            self.assertEqual(res_ws.status_code, 200)
            self.assertEqual(res_ws.json()["brand_name"], "Apex Venture Advisory")

            sample = [{
                "id": self.test_story_id,
                "title": "Cerebras Launches WSE-4",
                "category": "AI_RESEARCH",
                "summary": "Fast inference.",
                "why_it_matters": "6x faster.",
                "virality_score": 97,
                "source": "Wire",
                "link": "https://extrovertnerd.com",
                "metrics": ["2,400 tok/s"],
                "key_quotes": ["Speed matters."]
            }]
            manifest = run_multi_platform_syndication(stories=sample, date_display="26 NOV 2026", workspace_id=ws_id)
            self.assertEqual(manifest["platforms"]["twitter"]["status"], "pending_approval")
            self.assertEqual(manifest["platforms"]["linkedin"]["status"], "pending_approval")
            self.assertEqual(manifest["platforms"]["newsletter"]["status"], "pending_approval")

            res_list = self.client.get(f"/api/v1/agency/approvals?workspace_id={ws_id}", headers={"X-API-Key": _TEST_ADMIN_KEY})
            self.assertEqual(res_list.status_code, 200)
            items = res_list.json()["items"]
            self.assertGreaterEqual(len(items), 3)

            item_id = items[0]["id"]
            res_rev = self.client.post(
                f"/api/v1/agency/approvals/{item_id}/review",
                json={"decision": "APPROVED"},
                headers={"X-API-Key": _TEST_ADMIN_KEY}
            )
            self.assertEqual(res_rev.status_code, 200)
            self.assertEqual(res_rev.json()["status"], "APPROVED")

    def test_14_slack_enterprise_dispatcher(self):
        with patch.dict(os.environ, {"SLACK_WEBHOOK_URL": ""}, clear=False):
            res_off = dispatch_slack_briefing("Test Title", "Test Summary", ["$50M"], "https://extrovertnerd.com")
            self.assertEqual(res_off["status"], "ready_offline")

        mock_ok = MagicMock(status_code=200)
        with patch.dict(os.environ, {"SLACK_WEBHOOK_URL": "https://hooks.slack.com/services/T00/B00/XXX"}, clear=False):
            with patch("platforms.slack.dispatcher.requests.post", return_value=mock_ok) as m_post:
                res_live = dispatch_slack_briefing("Test Title", "Test Summary", ["$50M"], "https://extrovertnerd.com")
                self.assertEqual(res_live["status"], "published")
                m_post.assert_called_once()

    def test_15_investor_alpha_tracker(self):
        kw = f"wafer_scale_{int(time.time())}"
        sig_id = record_pre_viral_signal(kw, velocity_ratio=4.5)
        self.assertGreater(sig_id, 0)
        self.assertTrue(confirm_mainstream_pickup(kw, lead_time_hours=36.0))
        metrics = get_investor_metrics()
        self.assertGreater(metrics["mrr_usd"], 0)
        self.assertGreaterEqual(metrics["pre_viral_alpha"]["mainstream_confirmed"], 1)

    def test_16_terminal_features_free_and_pro(self):
        from platforms.telegram_pro.terminal_features import (
            set_user_role,
            get_user_role,
            format_role_takeaway,
            format_contrarian_radar,
            format_weekly_recap,
            format_cross_story_brief_tg,
            format_entity_battlecard_tg,
            format_team_brief,
        )
        from platforms.telegram_pro.subscription_engine import check_feature_access, set_user_subscription

        uid = (int(time.time() * 1000) % 1000000000) + 100
        # Free role lens
        self.assertEqual(set_user_role(uid, "engineer"), "engineer")
        self.assertEqual(get_user_role(uid), "engineer")
        lens = format_role_takeaway({"executive_impact": {"developer_engineer": "2x throughput"}, "why_it_matters": "Big"}, "engineer")
        self.assertIn("[ENGINEER LENS]", lens)
        self.assertIn("2x throughput", lens)

        # Free contrarian & recap
        contrarian = format_contrarian_radar(limit=3)
        self.assertIn("CONTRARIAN", contrarian)
        self.assertEqual(EMOJI_PATTERN.findall(contrarian), [])

        recap = format_weekly_recap(limit=3)
        self.assertIn("SAGA RECAP", recap)
        self.assertEqual(EMOJI_PATTERN.findall(recap), [])

        # Pro gating for /brief_me, /battlecard, /team_brief
        for feat in ("brief_me", "battlecard", "team_brief"):
            self.assertFalse(check_feature_access(uid, feat)["granted"])

        set_user_subscription(uid, tier="pro", duration_days=30)
        for feat in ("brief_me", "battlecard", "team_brief"):
            self.assertTrue(check_feature_access(uid, feat)["granted"])

        brief_tg = format_cross_story_brief_tg("Cerebras")
        self.assertIn("RESEARCH BRIEF", brief_tg)
        self.assertEqual(EMOJI_PATTERN.findall(brief_tg), [])

        bc_tg = format_entity_battlecard_tg("Cerebras")
        self.assertIn("COMPETITOR BATTLECARD", bc_tg)
        self.assertEqual(EMOJI_PATTERN.findall(bc_tg), [])

        tb = format_team_brief(self.test_story_id)
        self.assertIsNotNone(tb)
        self.assertIn("READY TO FORWARD", tb)
        self.assertEqual(EMOJI_PATTERN.findall(tb), [])

        # API endpoints gated for Free, open for Pro
        self.assertEqual(self.client.get("/api/v1/battlecard/Cerebras", headers={"X-API-Key": _TEST_FREE_KEY}).status_code, 403)
        res_bc = self.client.get("/api/v1/battlecard/Cerebras", headers={"X-API-Key": _TEST_PRO_KEY})
        self.assertEqual(res_bc.status_code, 200)
        self.assertGreaterEqual(res_bc.json()["signal_count"], 1)

        res_br = self.client.get("/api/v1/brief?topic=Cerebras", headers={"X-API-Key": _TEST_PRO_KEY})
        self.assertEqual(res_br.status_code, 200)
        self.assertGreaterEqual(res_br.json()["story_count"], 1)

    def test_17_adversarial_security_loopholes(self):
        from api import serialize_story_row
        from bot_service import is_telegram_admin

        # 1. Unauthenticated billing portal & status enumeration blocked
        self.client.post("/api/v1/auth/logout")
        self.assertEqual(self.client.post("/api/v1/billing/portal", json={"email": "victim@extrovertnerd.com"}).status_code, 401)
        self.assertEqual(self.client.get("/api/v1/billing/status?email=victim@extrovertnerd.com").status_code, 401)

        # 2. Magic link not leaked in JSON by default
        with patch.dict(os.environ, {"ALLOW_DEV_MAGIC_LINK": "false"}, clear=False):
            res_ml = self.client.post("/api/v1/auth/magic-link", json={"email": "victim@extrovertnerd.com"})
            self.assertEqual(res_ml.status_code, 200)
            self.assertNotIn("magic_link", res_ml.json())

        # 3. Missing STRIPE_WEBHOOK_SECRET fails closed (503) even if STRIPE_SECRET_KEY is set
        with patch.dict(os.environ, {"STRIPE_WEBHOOK_SECRET": "", "STRIPE_SECRET_KEY": "sk_live_mock"}, clear=False):
            res_wh = self.client.post("/api/v1/billing/webhook", json={"type": "checkout.session.completed"})
            self.assertEqual(res_wh.status_code, 503)

        # 4. SQL wildcard / path traversal rejected on PDF endpoint
        res_bad_id = self.client.get("/api/v1/stories/%25/pdf", headers={"X-API-Key": _TEST_PRO_KEY})
        self.assertEqual(res_bad_id.status_code, 400)

        # 5. javascript: XSS URLs stripped cleanly to empty string (no broken '#')
        sanitized = serialize_story_row({"link": "javascript:alert(1)", "image_url": "data:text/html,<script>"})
        self.assertEqual(sanitized["link"], "")
        self.assertEqual(sanitized["image_url"], "")

        # 6. Telegram admin gate rejects non-admin
        with patch.dict(os.environ, {"TELEGRAM_ADMIN_IDS": "111222333"}, clear=False):
            self.assertFalse(is_telegram_admin(999888777))
            self.assertTrue(is_telegram_admin(111222333))

    def test_18_conversion_ux_sample_pdf_and_comparison(self):
        # Public sample PDF endpoint is disabled (403 without Pro)
        res_sample = self.client.get("/api/v1/stories/sample/pdf")
        self.assertEqual(res_sample.status_code, 403)

        # Portal HTML includes Free vs Pro comparison, 1 free PDF/day, and graceful modal handler
        html = self.client.get("/").text
        self.assertIn("Browse latest signals", html)
        self.assertIn("Follow @extrovertnerd on Telegram", html)
        self.assertNotIn("/api/v1/stories/sample/pdf", html)
        self.assertIn("handlePdfClick", html)
        self.assertEqual(EMOJI_PATTERN.findall(html), [])

    def test_19_mcp_jsonrpc_seo_permalink_legal_and_alpha(self):
        # 1. Live POST /mcp JSON-RPC 2.0
        res_init = self.client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            headers={"X-API-Key": _TEST_PRO_KEY}
        )
        self.assertEqual(res_init.status_code, 200)
        self.assertEqual(res_init.json()["result"]["serverInfo"]["name"], "extrovertnerd-intelligence")

        res_call = self.client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "search_tech_vault", "arguments": {"query": "Cerebras"}}},
            headers={"X-API-Key": _TEST_PRO_KEY}
        )
        self.assertEqual(res_call.status_code, 200)
        self.assertIn("Cerebras", res_call.json()["result"]["content"][0]["text"])

        # 2. SEO Story Permalink + Legal pages (zero emojis)
        for path in (f"/story/{self.test_story_id}", "/terms", "/privacy"):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 200)
            self.assertEqual(EMOJI_PATTERN.findall(r.text), [])

        # 3. Autonomous alpha tracking & admin failure alert
        from autonomous_engine import run_alpha_tracking_step, notify_admin_failure
        with patch("autonomous_engine.compute_trend_velocity", return_value=[{"keyword": "cerebras", "velocity_ratio": 3.5}]):
            alpha_res = run_alpha_tracking_step([{"title": "Cerebras WSE-4", "source": "TechCrunch", "primary_entity": "Cerebras"}])
            self.assertGreaterEqual(alpha_res["flagged"], 1)
            self.assertGreaterEqual(alpha_res["confirmed"], 1)

        with patch.dict(os.environ, {"TELEGRAM_PRO_BOT_TOKEN": "123:ABC", "TELEGRAM_ADMIN_CHAT_ID": "999"}, clear=False):
            with patch("requests.post") as m_post:
                notify_admin_failure("Simulated test failure")
                m_post.assert_called_once()

    def test_20_free_user_perspective_upgrades(self):
        # 1. Public Contrarian Radar endpoint
        res_c = self.client.get("/api/v1/stories/contrarian?limit=5")
        self.assertEqual(res_c.status_code, 200)
        self.assertIn("stories", res_c.json())
        if res_c.json()["stories"]:
            self.assertIn("conviction", res_c.json()["stories"][0])

        # 2. Newsletter subscription with cadence & vertical preferences
        sub_email = f"free_pref_{int(time.time())}@extrovertnerd.com"
        res_nl = self.client.post(
            "/api/v1/newsletter/subscribe",
            json={"email": sub_email, "cadence": "weekly", "topics": ["AI_RESEARCH", "CYBER_SECURITY"]}
        )
        self.assertEqual(res_nl.status_code, 200)
        self.assertEqual(res_nl.json()["cadence"], "weekly")
        self.assertEqual(res_nl.json()["topics"], ["AI_RESEARCH", "CYBER_SECURITY"])

        conn = get_db_connection()
        row = conn.execute("SELECT cadence, topics_json FROM subscribers WHERE email = ?", (sub_email,)).fetchone()
        conn.close()
        self.assertIsNotNone(row)
        self.assertEqual(row[0], "weekly")
        self.assertIn("AI_RESEARCH", row[1])

        # 3. Web portal contains Role Lens, Contrarian Radar, and Cadence/Topic selectors with zero emojis
        html = self.client.get("/").text
        self.assertNotIn("Role lens:", html)
        self.assertIn("Contrarian radar", html)
        self.assertIn("nlCadence", html)
        self.assertIn("nlTopic", html)
        self.assertEqual(EMOJI_PATTERN.findall(html), [])

    def test_21_premium_user_perspective_upgrades(self):
        from platforms.telegram_pro.terminal_features import (
            build_personalized_briefing_stories,
            format_personalized_briefing_text,
        )

        # 1. Personalized Pro briefing (/my_briefing)
        uid = (int(time.time() * 1000) % 1000000000) + 500
        add_watch_keyword(uid, "Cerebras")
        p_stories = build_personalized_briefing_stories(uid, limit=3)
        self.assertGreaterEqual(len(p_stories), 1)
        p_text = format_personalized_briefing_text(uid, p_stories)
        self.assertIn("PERSONALIZED PRO BRIEFING", p_text)
        self.assertEqual(EMOJI_PATTERN.findall(p_text), [])

        # 2. CSV & Markdown exports on Search and Battlecards
        res_csv = self.client.get("/api/v1/search?q=Cerebras&format=csv", headers={"X-API-Key": _TEST_PRO_KEY})
        self.assertEqual(res_csv.status_code, 200)
        self.assertIn("text/csv", res_csv.headers.get("content-type", ""))
        self.assertIn("Cerebras", res_csv.text)

        res_md = self.client.get("/api/v1/battlecard/Cerebras?format=markdown", headers={"X-API-Key": _TEST_PRO_KEY})
        self.assertEqual(res_md.status_code, 200)
        self.assertIn("text/markdown", res_md.headers.get("content-type", ""))
        self.assertIn("# ExtrovertNerd Battlecard: Cerebras", res_md.text)

        # 3. Cross-platform synced bookmarks
        pro_email = f"bmk_{int(time.time())}@extrovertnerd.com"
        _post_stripe_webhook(self.client, {
            "type": "checkout.session.completed",
            "data": {"object": {"customer": "cus_bmk", "customer_email": pro_email, "subscription": "sub_bmk", "metadata": {"email": pro_email}}}
        })
        with patch.dict(os.environ, {"ALLOW_DEV_MAGIC_LINK": "true", "ENV": "dev"}, clear=False):
            ml = self.client.post("/api/v1/auth/magic-link", json={"email": pro_email}).json()["magic_link"]
            self.client.get(f"/api/v1/auth/verify?token={ml.split('token=')[1]}", headers={"Accept": "application/json"})

        self.assertEqual(self.client.post(f"/api/v1/portal/bookmarks/{self.test_story_id}").status_code, 200)
        bmk_list = self.client.get("/api/v1/portal/bookmarks").json()["bookmarks"]
        self.assertTrue(any(b["id"] == self.test_story_id for b in bmk_list))
        self.assertEqual(self.client.delete(f"/api/v1/portal/bookmarks/{self.test_story_id}").status_code, 200)
        self.client.post("/api/v1/auth/logout")

    def test_22_developer_webhooks_and_ssrf_guard(self):
        from webhook_engine import dispatch_webhooks_for_stories, sign_webhook_payload

        # 1. Free key blocked from registering webhooks
        res_free = self.client.post(
            "/api/v1/webhooks",
            json={"url": "https://example.com/hook"},
            headers={"X-API-Key": _TEST_FREE_KEY}
        )
        self.assertEqual(res_free.status_code, 403)

        # 2. SSRF metadata IP blocked
        res_ssrf = self.client.post(
            "/api/v1/webhooks",
            json={"url": "http://169.254.169.254/latest/meta-data/"},
            headers={"X-API-Key": _TEST_PRO_KEY}
        )
        self.assertEqual(res_ssrf.status_code, 400)

        # 3. Register valid webhook, dispatch signed event, list & delete
        res_reg = self.client.post(
            "/api/v1/webhooks",
            json={"url": "https://webhook.site/extrovertnerd-test", "event_filter": "AI_RESEARCH", "min_score": 80},
            headers={"X-API-Key": _TEST_PRO_KEY}
        )
        self.assertEqual(res_reg.status_code, 200)
        wh = res_reg.json()
        self.assertTrue(wh["secret"].startswith("whsec_"))

        mock_ok = MagicMock(status_code=200)
        with patch("webhook_engine.requests.post", return_value=mock_ok) as m_post:
            disp = dispatch_webhooks_for_stories([{
                "id": self.test_story_id,
                "title": "Cerebras Launches WSE-4",
                "category": "AI_RESEARCH",
                "virality_score": 97,
                "metrics": ["$29M"]
            }])
            self.assertGreaterEqual(disp["delivered"], 1)
            m_post.assert_called()
            sent_headers = m_post.call_args.kwargs["headers"]
            sent_body = m_post.call_args.kwargs["data"]
            self.assertIn("X-ExtrovertNerd-Signature", sent_headers)
            ts_part = int(sent_headers["X-ExtrovertNerd-Signature"].split(",")[0].split("=")[1])
            self.assertEqual(
                sent_headers["X-ExtrovertNerd-Signature"],
                sign_webhook_payload(sent_body, wh["secret"], timestamp=ts_part)
            )

        res_list = self.client.get("/api/v1/webhooks", headers={"X-API-Key": _TEST_PRO_KEY})
        self.assertEqual(res_list.status_code, 200)
        self.assertTrue(any(h["id"] == wh["id"] for h in res_list.json()["webhooks"]))

        res_del = self.client.delete(f"/api/v1/webhooks/{wh['id']}", headers={"X-API-Key": _TEST_PRO_KEY})
        self.assertEqual(res_del.status_code, 200)

    def test_23_operator_investor_and_vertical_feeds(self):
        from autonomous_engine import update_health_telemetry, HEALTH_FILE

        # 1. .env.example exists & clean
        env_ex = os.path.join(BASE_DIR, ".env.example")
        self.assertTrue(os.path.exists(env_ex))
        with open(env_ex, "r", encoding="utf-8") as f:
            env_txt = f.read()
        self.assertEqual(EMOJI_PATTERN.findall(env_txt), [])
        self.assertNotIn(FORBIDDEN_KEYWORD, env_txt.lower())

        # 2. Source distribution in health telemetry
        update_health_telemetry({"status": "SUCCESS", "source_distribution": {"HackerNews": 12, "arXiv": 5}})
        with open(HEALTH_FILE, "r", encoding="utf-8") as f:
            health = json.load(f)
        self.assertEqual(health["source_distribution"]["HackerNews"], 12)

        # 3. Acquisition attribution in investor metrics
        attr_email = f"attr_{int(time.time())}@extrovertnerd.com"
        _post_stripe_webhook(self.client, {
            "type": "checkout.session.completed",
            "data": {"object": {
                "customer": "cus_attr_1",
                "customer_email": attr_email,
                "subscription": "sub_attr_1",
                "metadata": {"email": attr_email, "acquisition_source": "twitter"}
            }}
        })
        metrics = get_investor_metrics()
        self.assertIn("attribution_breakdown", metrics)
        self.assertGreaterEqual(metrics["attribution_breakdown"].get("twitter", 0), 1)

        # 4. Verticalized B2B intelligence feeds
        self.assertEqual(self.client.get("/api/v1/verticals/ai-economics", headers={"X-API-Key": _TEST_FREE_KEY}).status_code, 403)
        res_ai = self.client.get("/api/v1/verticals/ai-economics", headers={"X-API-Key": _TEST_PRO_KEY})
        self.assertEqual(res_ai.status_code, 200)
        self.assertEqual(res_ai.json()["vertical"], "ai_economics")
        self.assertGreaterEqual(res_ai.json()["count"], 1)

        res_zd = self.client.get("/api/v1/verticals/zero-day-radar", headers={"X-API-Key": _TEST_PRO_KEY})
        self.assertEqual(res_zd.status_code, 200)
        self.assertEqual(res_zd.json()["vertical"], "zero_day_radar")


    def test_21_cloudflare_security_audit_hardening(self):
        """Regression tests for Cloudflare Security Audit findings: open redirect, host poisoning, single-use magic-link, CSRF, SSRF."""
        # 1. Open redirect blocked on Stripe checkout
        res_redir = self.client.post(
            "/api/v1/billing/checkout",
            json={"email": "safe@extrovertnerd.com", "success_url": "https://evil.com/phish"}
        )
        self.assertEqual(res_redir.status_code, 400)

        # 2. Host header poisoning prevented when PUBLIC_PORTAL_URL is configured + single-use magic link jti
        sec_email = f"sec_{int(time.time())}@extrovertnerd.com"
        with patch.dict(os.environ, {
            "PUBLIC_PORTAL_URL": "https://extrovertnerd.com",
            "ALLOW_DEV_MAGIC_LINK": "true",
            "ENV": "dev"
        }, clear=False):
            res_ml = self.client.post(
                "/api/v1/auth/magic-link",
                json={"email": sec_email},
                headers={"Host": "evil.com"}
            )
            self.assertEqual(res_ml.status_code, 200)
            magic_url = res_ml.json()["magic_link"]
            self.assertTrue(magic_url.startswith("https://extrovertnerd.com/api/v1/auth/verify?token="))
            token = magic_url.split("token=")[1]

        # First verification succeeds; second verification (replay) is rejected
        res_v1 = self.client.get(f"/api/v1/auth/verify?token={token}", headers={"Accept": "application/json"})
        self.assertEqual(res_v1.status_code, 200)
        res_v2 = self.client.get(f"/api/v1/auth/verify?token={token}", headers={"Accept": "application/json"})
        self.assertEqual(res_v2.status_code, 401)

        # 3. Cross-origin CSRF blocked on cookie-authenticated portal mutation
        res_csrf = self.client.post(
            f"/api/v1/portal/bookmarks/{self.test_story_id}",
            headers={"Origin": "https://evil.com"}
        )
        self.assertEqual(res_csrf.status_code, 403)

        # 4. Internal/metadata hostname SSRF blocked in webhook registration
        res_ssrf_internal = self.client.post(
            "/api/v1/webhooks",
            json={"url": "http://metadata.internal/latest/meta-data/"},
            headers={"X-API-Key": _TEST_PRO_KEY}
        )
        self.assertEqual(res_ssrf_internal.status_code, 400)

        # 5. CSP frame-ancestors header present
        res_home = self.client.get("/")
        self.assertIn("frame-ancestors 'none'", res_home.headers.get("Content-Security-Policy", ""))

    def test_22_multipage_navigation_and_zero_emojis(self):
        """Verify all multi-page SaaS routes render 200 OK with shared navigation and zero emojis."""
        for route, expected_text in [
            ("/", "ExtrovertNerd"),
            ("/arcs", "Developing Story Arcs"),
            ("/radar", "Radar &amp; Telemetry"),
            ("/pricing", "Membership &amp; Pro Access"),
            ("/portal", "Subscriber Portal"),
            ("/terms", "Terms of Service"),
            ("/privacy", "Privacy Policy")
        ]:
            res = self.client.get(route)
            self.assertEqual(res.status_code, 200, f"Route {route} failed")
            self.assertIn(expected_text, res.text)
            self.assertIn('href="/arcs"', res.text)
            self.assertIn('href="/radar"', res.text)
            self.assertIn('href="https://t.me/extrovertnerd"', res.text)
            self.assertIn('href="/portal"', res.text)
            self.assertEqual(EMOJI_PATTERN.findall(res.text), [], f"Emoji found on {route}")
            self.assertNotIn(FORBIDDEN_KEYWORD, res.text.lower())


if __name__ == "__main__":
    unittest.main()
