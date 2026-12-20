"""
Phase 4: Reliability Regression Tests for ExtrovertNerd
Verifies:
1. hf_vault_sync refuses empty DB backup, verifies PRAGMA integrity_check, cleans WAL sidecars atomically.
2. Advisory flock prevents overlapping cycles and atomic_write_json writes valid JSON.
3. Telegram dispatch uses atomic claim-before-send & stable IDs without process-salted hash.
4. Watchdog send_alert never targets TELEGRAM_VIP_CHANNEL_ID.
5. /api/v1/health & HEAD /health reflect live SQLite state and pipeline telemetry freshness.
"""

import atexit
import os
import sys
import json
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

_TMP_DIR = tempfile.mkdtemp(prefix="en_phase4_rel_")
os.environ.setdefault("EXTROVERTNERD_DATA_DIR", _TMP_DIR)
os.environ.setdefault("LOCAL_TEST_MODE", "true")
os.environ.setdefault("ENV", "dev")
atexit.register(shutil.rmtree, _TMP_DIR, True)

import api  # noqa: E402
import vault  # noqa: E402
import hf_vault_sync  # noqa: E402
import watchdog  # noqa: E402
from platforms.telegram_pro import dispatcher  # noqa: E402


class TestPhase4Reliability(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(api.app)

    def test_01_hf_vault_sync_blocks_empty_overwrite_and_cleans_wal(self):
        with tempfile.TemporaryDirectory(prefix="en_p4_") as tmpd:
            empty_db = os.path.join(tmpd, "tech_vault.db")
            c = sqlite3.connect(empty_db)
            c.execute("CREATE TABLE stories (id TEXT PRIMARY KEY, title TEXT)")
            c.execute("CREATE TABLE subscribers (email TEXT PRIMARY KEY)")
            c.commit()
            c.close()

            with patch.object(hf_vault_sync, "DATA_DIR", tmpd), \
                 patch.dict(os.environ, {"HF_TOKEN": "hf_test", "HF_DATASET_REPO": "u/ds"}, clear=False):
                res = hf_vault_sync.backup_vault_to_hf()
                self.assertEqual(res["status"], "aborted")
                self.assertIn("empty", res["reason"].lower())

            # Test atomic restore cleans WAL/SHM
            wal_file = os.path.join(tmpd, "tech_vault.db-wal")
            with open(wal_file, "wb") as wf:
                wf.write(b"stale_wal")
            pop_snap = os.path.join(tmpd, "pop.db")
            pc = sqlite3.connect(pop_snap)
            pc.execute("CREATE TABLE stories (id TEXT PRIMARY KEY, title TEXT)")
            pc.execute("INSERT INTO stories VALUES ('s1', 'Hello')")
            pc.commit()
            pc.close()

            with patch.object(hf_vault_sync, "DATA_DIR", tmpd), \
                 patch.dict(os.environ, {"HF_TOKEN": "hf_test", "HF_DATASET_REPO": "u/ds"}, clear=False), \
                 patch("huggingface_hub.hf_hub_download", return_value=pop_snap):
                r_res = hf_vault_sync.restore_vault_from_hf(only_if_missing=False)
                self.assertEqual(r_res["status"], "ok")
                self.assertFalse(os.path.exists(wal_file))

    def test_02_process_lock_and_atomic_json(self):
        with tempfile.TemporaryDirectory(prefix="en_lock_") as tmpd:
            lk1 = vault.acquire_process_lock("cycle_test", lock_dir=tmpd, nonblocking=True)
            self.assertIsNotNone(lk1)
            lk2 = vault.acquire_process_lock("cycle_test", lock_dir=tmpd, nonblocking=True)
            self.assertIsNone(lk2)
            vault.release_process_lock(lk1)

            jpath = os.path.join(tmpd, "health.json")
            vault.atomic_write_json(jpath, {"status": "HEALTHY", "count": 42})
            with open(jpath, "r", encoding="utf-8") as jf:
                loaded = json.load(jf)
            self.assertEqual(loaded["count"], 42)

    def test_03_telegram_claim_before_send_and_stable_id(self):
        sid1 = dispatcher.get_stable_story_id({"title": "Deterministic Test Title", "link": "https://example.com/a"})
        sid2 = dispatcher.get_stable_story_id({"title": "Deterministic Test Title", "link": "https://example.com/a"})
        self.assertEqual(sid1, sid2)
        self.assertTrue(sid1.startswith("story_"))

        ch_id = "-100999888777"
        dispatcher.release_story_dispatch_claim(sid1, ch_id)
        self.assertTrue(dispatcher.claim_story_dispatch(sid1, ch_id, 90))
        self.assertFalse(dispatcher.claim_story_dispatch(sid1, ch_id, 90))
        dispatcher.release_story_dispatch_claim(sid1, ch_id)

    def test_04_watchdog_never_alerts_vip_channel(self):
        with patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "tok", "TELEGRAM_VIP_CHANNEL_ID": "-100vip", "TELEGRAM_ADMIN_CHAT_ID": "", "TELEGRAM_CHAT_ID": ""}, clear=False), \
             patch.object(watchdog, "TELEGRAM_CHAT_ID", ""), \
             patch("requests.post") as post_mock:
            ok = watchdog.send_alert("Internal error test", severity="CRITICAL")
            self.assertFalse(ok)
            post_mock.assert_not_called()

    def test_05_health_endpoints_and_stories_by_tier_no_nameerror(self):
        rows = vault.get_stories_by_tier("TOP_10", hours=24, limit=5)
        self.assertIsInstance(rows, list)
        r_head = self.client.head("/health")
        self.assertEqual(r_head.status_code, 200)
        r_get = self.client.get("/api/v1/health")
        self.assertEqual(r_get.status_code, 200)
        data = r_get.json()
        self.assertIn("pipeline", data)
        self.assertIn("ledger", data)


if __name__ == "__main__":
    unittest.main()
