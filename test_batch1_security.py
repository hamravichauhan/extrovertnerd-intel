"""
Isolated Batch 1 Security Regression Suite for ExtrovertNerd (News_gen_new).
Runs strictly against a fresh temporary EXTROVERTNERD_DATA_DIR so production DB/keys are never touched.
"""

import atexit
import hashlib
import hmac
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

_TMP_DATA_DIR = tempfile.mkdtemp(prefix="en_batch1_sec_")
os.environ["EXTROVERTNERD_DATA_DIR"] = _TMP_DATA_DIR
os.environ["LOCAL_TEST_MODE"] = "true"
os.environ["ENV"] = "dev"
atexit.register(shutil.rmtree, _TMP_DATA_DIR, True)

from fastapi.testclient import TestClient  # noqa: E402

import auth_manager  # noqa: E402
import api  # noqa: E402
from platforms.newsletter.dispatcher import dispatch_newsletter_edition  # noqa: E402
from platforms.newsletter.generator import build_daily_newsletter  # noqa: E402
from platforms.telegram_pro.subscription_engine import (  # noqa: E402
    activate_stripe_subscription,
    generate_telegram_link_code,
    get_user_subscription,
    init_subscription_db,
    link_telegram_to_email,
)
from scripts.invalidate_telegram_link_codes import invalidate_all_link_codes  # noqa: E402
from scripts.migrate_api_keys import migrate_file  # noqa: E402
from syndication_engine import run_multi_platform_syndication  # noqa: E402
from vault import DB_PATH, get_db_connection, init_vault  # noqa: E402

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _sign_stripe_payload(payload: dict, secret: str) -> tuple[bytes, str]:
    raw = json.dumps(payload).encode("utf-8")
    ts = int(time.time())
    signed_payload = f"{ts}.{raw.decode('utf-8')}".encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return raw, f"t={ts},v1={sig}"


class TestBatch1Security(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_vault()
        init_subscription_db()
        cls.client = TestClient(api.app)

    def setUp(self):
        auth_manager.reset_failed_auth_cache()

    def test_01_git_untracked_and_gitignore(self):
        tracked = subprocess.check_output(
            ["git", "ls-files", "data/tech_vault.db"],
            cwd=BASE_DIR,
            text=True,
        ).strip()
        self.assertEqual(tracked, "")

        chk = subprocess.run(
            ["git", "check-ignore", "data/tech_vault.db"],
            cwd=BASE_DIR,
            capture_output=True,
            text=True,
        )
        self.assertEqual(chk.returncode, 0)

        # Verify hf_vault_sync restore cleans stale WAL/SHM and chmods secrets
        import hf_vault_sync
        sync_data_dir = hf_vault_sync.DATA_DIR
        live_db = os.path.join(sync_data_dir, "tech_vault.db")
        saved_db = live_db + ".test_bak"
        if os.path.exists(live_db):
            shutil.copy2(live_db, saved_db)
        fake_dl_dir = tempfile.mkdtemp(prefix="hf_dl_mock_")
        fake_db = os.path.join(fake_dl_dir, "tech_vault.db")
        import sqlite3
        c = sqlite3.connect(fake_db)
        c.executescript("CREATE TABLE t (x INTEGER); INSERT INTO t VALUES (1);")
        c.commit()
        c.close()

        stale_wal = os.path.join(sync_data_dir, "tech_vault.db-wal")
        with open(stale_wal, "wb") as f:
            f.write(b"stale_wal_junk")

        def _mock_dl(**kwargs):
            fn = kwargs["filename"]
            if fn == "tech_vault.db":
                return fake_db
            raise FileNotFoundError(fn)

        try:
            with patch.dict(os.environ, {"HF_TOKEN": "hf_test_tok", "HF_DATASET_REPO": "u/ds"}, clear=False), \
                 patch("huggingface_hub.hf_hub_download", side_effect=_mock_dl):
                res = hf_vault_sync.restore_vault_from_hf()
                self.assertEqual(res["status"], "ok")
                self.assertIn("tech_vault.db", res["restored"])
                self.assertFalse(os.path.exists(stale_wal))
        finally:
            if os.path.exists(saved_db):
                shutil.move(saved_db, live_db)
            shutil.rmtree(fake_dl_dir, ignore_errors=True)
            from vault import _VAULT_INIT_LOCK
            import vault
            with _VAULT_INIT_LOCK:
                vault._VAULT_INITIALIZED_PATH = None
            init_vault()
            init_subscription_db()

    def test_02_telegram_link_code_entropy_hashing_lockout_and_invalidation_script(self):
        email = f"tgsec_{int(time.time())}@extrovertnerd.com"
        activate_stripe_subscription(None, email, "cus_tg_sec", "sub_tg_sec", tier="ultra")

        # Insert legacy 6-char plaintext link code and verify invalidation script clears it
        conn = get_db_connection()
        conn.execute(
            "INSERT OR REPLACE INTO telegram_link_codes (code, email, expires_at, used) VALUES (?, ?, ?, 0)",
            ("ABC123", email, int(time.time()) + 3600),
        )
        conn.commit()
        conn.close()

        dry = invalidate_all_link_codes(DB_PATH, dry_run=True)
        self.assertGreaterEqual(dry["active_before"], 1)
        inv = invalidate_all_link_codes(DB_PATH, dry_run=False)
        self.assertEqual(inv["status"], "invalidated")
        self.assertGreaterEqual(inv["invalidated"], 1)

        # New link code has >= 20 chars entropy and plaintext is not stored in SQLite
        code = generate_telegram_link_code(email)
        self.assertGreaterEqual(len(code), 20)
        conn = get_db_connection()
        stored_row = conn.execute("SELECT code FROM telegram_link_codes WHERE email = ? AND used = 0", (email,)).fetchone()
        conn.close()
        self.assertIsNotNone(stored_row)
        self.assertNotEqual(stored_row[0], code)
        self.assertEqual(len(stored_row[0]), 64)

        # 5 failed attempts lock out user and invalidate active code
        uid = 99887766
        for _ in range(5):
            bad_res = link_telegram_to_email(uid, email, link_code="wrong_code_guess")
            self.assertFalse(bad_res["linked"])
        locked_res = link_telegram_to_email(uid, email, link_code=code)
        self.assertFalse(locked_res["linked"])
        self.assertIn("Too many failed verification attempts", locked_res["reason"])

        # After clearing attempt lock (new test user/email), single-use + prior-code invalidation works
        email2 = f"tgsec2_{int(time.time())}@extrovertnerd.com"
        activate_stripe_subscription(None, email2, "cus_tg_sec2", "sub_tg_sec2", tier="ultra")
        c1 = generate_telegram_link_code(email2)
        c2 = generate_telegram_link_code(email2)
        self.assertFalse(link_telegram_to_email(uid + 1, email2, link_code=c1)["linked"])
        self.assertTrue(link_telegram_to_email(uid + 1, email2, link_code=c2)["linked"])
        self.assertFalse(link_telegram_to_email(uid + 2, email2, link_code=c2)["linked"])

    def test_03_agency_routes_disabled_by_default(self):
        admin_secret = "test_admin_secret_12345"
        with patch.dict(os.environ, {"ADMIN_API_KEY": admin_secret, "ENABLE_AGENCY_ROUTES": "false"}, clear=False):
            hdr = {"X-API-Key": admin_secret}
            self.assertEqual(self.client.get("/api/v1/agency/workspaces", headers=hdr).status_code, 404)
            self.assertEqual(self.client.post("/api/v1/agency/workspaces", json={"workspace_id": "w1", "brand_name": "B"}, headers=hdr).status_code, 404)
            self.assertEqual(self.client.get("/api/v1/agency/approvals", headers=hdr).status_code, 404)
            self.assertEqual(self.client.post("/api/v1/agency/approvals/1/review", json={"decision": "APPROVED"}, headers=hdr).status_code, 404)

            # Even if a workspace with slack webhook exists in DB, syndication ignores it while disabled
            from agency_engine import create_or_update_workspace
            create_or_update_workspace("saved_ws", "Saved", slack_webhook_url="https://hooks.slack.com/services/T/B/X", require_approval=False)
            with patch("syndication_engine.dispatch_slack_briefing", return_value={"status": "ready_offline"}) as m_slack, \
                 patch("syndication_engine.dispatch_newsletter_edition", return_value={"status": "ready_offline"}), \
                 patch("syndication_engine.dispatch_twitter_thread", return_value={"status": "ready_offline"}), \
                 patch("syndication_engine.dispatch_linkedin_deck_and_post", return_value={"status": "ready_offline"}):
                run_multi_platform_syndication(
                    stories=[{"id": "s1", "title": "Test Signal", "category": "AI", "summary": "Body", "virality_score": 90, "link": "https://example.com"}],
                    date_display="16 DEC 2026",
                    workspace_id="saved_ws",
                )
                for c_args in m_slack.call_args_list:
                    self.assertIsNone(c_args.kwargs.get("webhook_url"))

    def test_04_stripe_idempotency_status_checks_and_key_revocation(self):
        wh_secret = "whsec_batch1_test_secret"
        email = f"stripe_rev_{int(time.time())}@extrovertnerd.com"
        cust_id = "cus_rev_001"
        tg_uid = 66554433

        # Missing secret -> 503 fail closed
        with patch.dict(os.environ, {"STRIPE_WEBHOOK_SECRET": ""}, clear=False):
            r_nosig = self.client.post("/api/v1/billing/webhook", json={"type": "checkout.session.completed"})
            self.assertEqual(r_nosig.status_code, 503)

        # Checkout completed (idempotent event id)
        evt_checkout = {
            "id": "evt_checkout_unique_1",
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "customer": cust_id,
                    "customer_email": email,
                    "subscription": "sub_rev_1",
                    "payment_status": "paid",
                    "client_reference_id": str(tg_uid),
                    "metadata": {"email": email, "tier": "ultra", "telegram_user_id": str(tg_uid)},
                }
            },
        }
        body, sig = _sign_stripe_payload(evt_checkout, wh_secret)
        with patch.dict(os.environ, {"STRIPE_WEBHOOK_SECRET": wh_secret, "TELEGRAM_PRO_BOT_TOKEN": ""}, clear=False):
            r1 = self.client.post("/api/v1/billing/webhook", content=body, headers={"Stripe-Signature": sig})
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r1.json()["status"], "processed")

            # Repeated event ID ignored
            r_dup = self.client.post("/api/v1/billing/webhook", content=body, headers={"Stripe-Signature": sig})
            self.assertEqual(r_dup.status_code, 200)
            self.assertEqual(r_dup.json()["status"], "already_processed")

        # Provision an Ultra API key for this customer
        issued = auth_manager.generate_new_api_key(tier="ultra", owner=email)
        user_api_key = issued["api_key"]
        self.assertEqual(self.client.get("/api/v1/keys/verify", headers={"X-API-Key": user_api_key}).status_code, 200)

        # customer.subscription.updated with status='past_due' revokes access AND API key
        evt_past_due = {
            "id": "evt_sub_past_due_1",
            "type": "customer.subscription.updated",
            "data": {"object": {"customer": cust_id, "status": "past_due", "metadata": {"email": email}}},
        }
        body_pd, sig_pd = _sign_stripe_payload(evt_past_due, wh_secret)
        with patch.dict(os.environ, {"STRIPE_WEBHOOK_SECRET": wh_secret}, clear=False):
            r_pd = self.client.post("/api/v1/billing/webhook", content=body_pd, headers={"Stripe-Signature": sig_pd})
            self.assertEqual(r_pd.status_code, 200)
            self.assertTrue(r_pd.json()["revoked"])
            self.assertGreaterEqual(r_pd.json()["keys_revoked"], 1)

        self.assertFalse(get_user_subscription(tg_uid)["is_pro"])
        self.assertEqual(self.client.get("/api/v1/keys/verify", headers={"X-API-Key": user_api_key}).status_code, 401)

        # Re-activate and test charge.refunded + charge.dispute.created revocation
        for eid_prefix, evt_type, extra in [
            ("refund", "charge.refunded", {"refunded": True, "amount_refunded": 7900}),
            ("dispute", "charge.dispute.created", {}),
        ]:
            activate_stripe_subscription(None, email, cust_id, "sub_rev_2", tier="ultra")
            k2 = auth_manager.generate_new_api_key(tier="ultra", owner=email)["api_key"]
            evt_rev = {
                "id": f"evt_{eid_prefix}_1",
                "type": evt_type,
                "data": {"object": {"customer": cust_id, **extra}},
            }
            b_rev, s_rev = _sign_stripe_payload(evt_rev, wh_secret)
            with patch.dict(os.environ, {"STRIPE_WEBHOOK_SECRET": wh_secret}, clear=False):
                r_rev = self.client.post("/api/v1/billing/webhook", content=b_rev, headers={"Stripe-Signature": s_rev})
                self.assertEqual(r_rev.status_code, 200)
                self.assertTrue(r_rev.json()["revoked"])
            self.assertEqual(self.client.get("/api/v1/keys/verify", headers={"X-API-Key": k2}).status_code, 401)

    def test_05_api_keys_hashing_migration_revocation_and_fail_closed_secrets(self):
        # 1. Default hardcoded keys rejected even before any store exists
        for dev_key in auth_manager.REMOVED_DEFAULT_KEYS:
            r = self.client.get("/api/v1/keys/verify", headers={"X-API-Key": dev_key})
            self.assertEqual(r.status_code, 401)

        # 2. Migration script converts plaintext v1 file, strips default dev keys, creates backup
        mig_path = os.path.join(_TMP_DATA_DIR, "mig_api_keys.json")
        with open(mig_path, "w", encoding="utf-8") as f:
            json.dump({
                "agy_free_dev_001": {"tier": "free", "owner": "dev@extrovertnerd.io", "daily_limit": 100},
                "agy_admin_master_secret": {"tier": "admin", "owner": "admin@extrovertnerd.io", "daily_limit": 1000000},
                "agy_pro_real_customer_xyz": {"tier": "pro", "owner": "real@customer.com", "daily_limit": 10000},
            }, f)
        mig_res = migrate_file(mig_path, dry_run=False, backup=True)
        self.assertEqual(mig_res["removed_dev_keys"], 2)
        self.assertEqual(mig_res["migrated_keys"], 1)
        self.assertTrue(os.path.exists(mig_res["backup_path"]))
        with open(mig_path, "r", encoding="utf-8") as f:
            raw_after = f.read()
        self.assertNotIn("agy_pro_real_customer_xyz", raw_after)
        self.assertIn(auth_manager.hash_api_key("agy_pro_real_customer_xyz"), raw_after)

        # 3. Generated keys stored hashed only + revocation works via admin endpoint
        admin_secret = "admin_test_secret_hash_8899"
        with patch.dict(os.environ, {"ADMIN_API_KEY": admin_secret}, clear=False):
            r_gen = self.client.post(
                "/api/v1/keys/generate?tier=pro&owner=hashcheck@extrovertnerd.com",
                headers={"X-API-Key": admin_secret},
            )
            self.assertEqual(r_gen.status_code, 200)
            new_tok = r_gen.json()["api_key"]
            with open(auth_manager.KEYS_FILE, "r", encoding="utf-8") as f:
                disk_text = f.read()
            self.assertNotIn(new_tok, disk_text)
            self.assertIn(auth_manager.hash_api_key(new_tok), disk_text)

            self.assertEqual(self.client.get("/api/v1/keys/verify", headers={"X-API-Key": new_tok}).status_code, 200)
            r_rev = self.client.post(
                "/api/v1/keys/revoke",
                json={"identifier": new_tok, "reason": "compromised"},
                headers={"X-API-Key": admin_secret},
            )
            self.assertEqual(r_rev.status_code, 200)
            self.assertEqual(self.client.get("/api/v1/keys/verify", headers={"X-API-Key": new_tok}).status_code, 401)

        # 4. Fail closed when PORTAL_SESSION_SECRET or TELEGRAM_WEBHOOK_SECRET or ADMIN_API_KEY missing
        with patch.dict(os.environ, {"PORTAL_SESSION_SECRET": "", "TELEGRAM_WEBHOOK_SECRET": "", "ADMIN_API_KEY": ""}, clear=False):
            self.assertEqual(self.client.post("/api/v1/auth/magic-link", json={"email": "u@example.com"}).status_code, 503)
            self.assertEqual(self.client.post("/api/v1/telegram/webhook", json={"update_id": 1}).status_code, 503)
            self.assertEqual(self.client.get("/api/v1/telemetry").status_code, 403)

    def test_06_newsletter_per_recipient_and_html_escaping(self):
        # 1. HTML escaping + safe URL filtering in newsletter generator
        xss_story = {
            "title": '<script>alert("xss")</script> Nvidia',
            "summary": '<img src=x onerror=alert(1)> summary',
            "why_it_matters": '<b>bold</b> & "quoted"',
            "metrics": ['<svg onload=alert(1)>'],
            "key_quotes": ['"><script>evil()</script>'],
            "link": "javascript:alert(1)",
            "source": "Wire<script>",
            "arc_timeline": [{"date": "2026-12-01", "source": "<b>S</b>", "title": "<script>t</script>"}],
        }
        out_dir = tempfile.mkdtemp(prefix="nl_xss_")
        try:
            files = build_daily_newsletter([xss_story], {"AI": [xss_story]}, "16 DEC 2026", out_dir)
            with open(files["html"], "r", encoding="utf-8") as f:
                nl_html = f.read()
            self.assertNotIn("<script>", nl_html)
            self.assertNotIn("<img src=x", nl_html)
            self.assertNotIn("<svg onload", nl_html)
            self.assertNotIn("javascript:alert(1)", nl_html)
            self.assertIn("&lt;script&gt;", nl_html)
        finally:
            shutil.rmtree(out_dir, ignore_errors=True)

        # 2. One email per recipient (Resend and Mailgun)
        recips = ["a@example.com", "b@example.com", "A@example.com", "c@example.com"]
        mock_ok = MagicMock(status_code=200)
        mock_ok.json.return_value = {"id": "msg_1"}

        with patch.dict(os.environ, {"RESEND_API_KEY": "re_test", "MAILGUN_API_KEY": "", "BEEHIIV_API_KEY": "", "NEWSLETTER_WEBHOOK_URL": ""}, clear=False), \
             patch("platforms.newsletter.dispatcher.requests.post", return_value=mock_ok) as m_resend:
            res = dispatch_newsletter_edition("Subject", "<p>Body</p>", recipients=recips)
            self.assertEqual(res["status"], "published")
            self.assertEqual(res["recipient_count"], 3)
            self.assertEqual(m_resend.call_count, 3)
            for call in m_resend.call_args_list:
                self.assertEqual(len(call.kwargs["json"]["to"]), 1)

        with patch.dict(os.environ, {"RESEND_API_KEY": "", "MAILGUN_API_KEY": "mg_key", "MAILGUN_DOMAIN": "mg.example.com", "BEEHIIV_API_KEY": "", "NEWSLETTER_WEBHOOK_URL": ""}, clear=False), \
             patch("platforms.newsletter.dispatcher.requests.post", return_value=mock_ok) as m_mg:
            res_mg = dispatch_newsletter_edition("Subject", "<p>Body</p>", recipients=recips)
            self.assertEqual(res_mg["status"], "published")
            self.assertEqual(res_mg["recipient_count"], 3)
            self.assertEqual(m_mg.call_count, 3)
            for call in m_mg.call_args_list:
                self.assertNotIn(",", call.kwargs["data"]["to"])


if __name__ == "__main__":
    unittest.main()
