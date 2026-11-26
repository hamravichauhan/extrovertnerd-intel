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

import os
import re
import json
import time
import tempfile
import unittest
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient

from api import app
from vault import init_vault, get_db_connection
from platforms.telegram_pro.subscription_engine import (
    init_subscription_db,
    get_user_subscription,
    get_subscription_by_email_or_customer,
)
from platforms.newsletter.dispatcher import dispatch_newsletter_edition
from platforms.linkedin.dispatcher import dispatch_linkedin_deck_and_post
from syndication_engine import run_multi_platform_syndication

EMOJI_PATTERN = re.compile(r'[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]')
FORBIDDEN_KEYWORD = "".join(["anti", "gravity"])
BASE_DIR = os.path.dirname(os.path.abspath(__file__))


class TestSaaSAndDispatchers(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        init_vault()
        init_subscription_db()
        cls.client = TestClient(app)
        cls.test_story_id = f"saas_test_story_{int(time.time() * 1000)}"
        conn = get_db_connection()
        cur = conn.cursor()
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
            97,
            "2026-11-26T12:00:00Z",
            "TOP_10",
            "Reduces inference latency by 6x for enterprise AI deployments.",
            json.dumps(["$29M", "2,400 tok/s", "900,000 cores"]),
            json.dumps(["Inference speed is now the primary bottleneck for agentic systems."]),
            json.dumps({"engineering": "Migrate high-throughput inference endpoints."})
        ))
        conn.commit()
        conn.close()

    def test_01_web_saas_portal_and_zero_emojis(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        html = res.text
        self.assertIn("ExtrovertNerd Tech Intelligence", html)
        self.assertIn("STORY ARC EXPLORER", html)
        self.assertIn("/api/v1/billing/checkout", html)
        self.assertIn(f"/api/v1/stories/{self.test_story_id}/pdf", html)
        self.assertEqual(EMOJI_PATTERN.findall(html), [], "Web portal HTML must contain zero emojis")
        self.assertNotIn(FORBIDDEN_KEYWORD, html.lower())

    def test_02_direct_pdf_dossier_download(self):
        res = self.client.get(f"/api/v1/stories/{self.test_story_id}/pdf")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers.get("content-type"), "application/pdf")
        self.assertTrue(res.content.startswith(b"%PDF"), "Response must be a valid PDF binary")

        res_404 = self.client.get("/api/v1/stories/nonexistent_story_999999/pdf")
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
        with patch.dict(os.environ, {"STRIPE_WEBHOOK_SECRET": ""}, clear=False):
            res = self.client.post("/api/v1/billing/webhook", json=checkout_event)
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
        with patch.dict(os.environ, {"STRIPE_WEBHOOK_SECRET": ""}, clear=False):
            res_web = self.client.post("/api/v1/billing/webhook", json=web_event)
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
        with patch.dict(os.environ, {"STRIPE_WEBHOOK_SECRET": ""}, clear=False):
            res_del = self.client.post("/api/v1/billing/webhook", json=cancel_event)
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
            "syndication_engine.py",
        ]
        for rel_path in required_files:
            full_path = os.path.join(BASE_DIR, rel_path)
            self.assertTrue(os.path.exists(full_path), f"Missing required file: {rel_path}")
            with open(full_path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertEqual(EMOJI_PATTERN.findall(content), [], f"Emoji found in {rel_path}")
            self.assertNotIn(FORBIDDEN_KEYWORD, content.lower(), f"Forbidden keyword found in {rel_path}")


if __name__ == "__main__":
    unittest.main()
