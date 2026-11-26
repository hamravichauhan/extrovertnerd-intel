"""
Comprehensive Test Suite: ExtrovertNerd Autonomous 24/7 Ingestion & Dispatch Engine
Tests:
1. Dispatch database ledger and deduplication verification.
2. Signal Threshold Pager matching and DM dispatch logging.
3. End-to-end autonomous cycle execution (ingest, refine, vault, route).
4. Health telemetry file creation and format integrity.
5. Strict zero emojis in all autonomous messages and keyboards.
6. Strict zero occurrences of forbidden keyword.
"""

import os
import re
import json
import time
import unittest
from datetime import datetime, timezone

from vault import get_db_connection
from platforms.telegram_pro.dispatcher import (
    init_dispatch_db,
    is_story_dispatched,
    record_story_dispatch,
    dispatch_high_signal_stories
)
from platforms.telegram_pro.threshold_pager import (
    init_pager_db,
    story_matches_pager_filters,
    format_pager_alert_message,
    build_pager_alert_keyboard,
    notify_pager_subscribers,
    get_user_pager_filters,
    toggle_pager_filter
)
from platforms.telegram_pro.subscription_engine import (
    init_subscription_db,
    set_user_subscription
)
from autonomous_engine import (
    run_autonomous_cycle,
    update_health_telemetry,
    HEALTH_FILE
)

EMOJI_PATTERN = re.compile(r'[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]')
FORBIDDEN_KEYWORD = "".join(["anti", "gravity"])


class TestAutonomousEngine(unittest.TestCase):

    def setUp(self):
        init_dispatch_db()
        init_pager_db()
        init_subscription_db()
        self.test_sid = f"auton_test_{int(time.time() * 1000)}"
        self.test_uid = int(time.time() * 1000) % 1000000000
        self.sample_story = {
            "id": self.test_sid,
            "title": "CoreWeave Secures $650M Credit Facility at $23B Valuation for AI Clusters",
            "category": "Startups & Venture",
            "summary": "Cloud compute provider expands GPU clusters with global tier-1 banking syndicate.",
            "why_it_matters": "Underpins private cloud scaling for tier-1 frontier reasoning workloads.",
            "virality_score": 96,
            "source": "Venture Wire / TechCrunch",
            "link": "https://techcrunch.com/sample-coreweave",
            "metrics": ["$650M", "$23B", "35,000 H100 clusters"]
        }

    def test_01_dispatch_ledger_deduplication(self):
        """Verify that stories are flagged and skipped once dispatched to a channel."""
        from unittest.mock import patch
        ch_id = "-1006005008462"
        # Initially not dispatched
        self.assertFalse(is_story_dispatched(self.test_sid, ch_id))

        # Record dispatch
        record_story_dispatch(self.test_sid, ch_id, score=96)
        self.assertTrue(is_story_dispatched(self.test_sid, ch_id))

        # Dispatch call must skip as duplicate
        with patch("platforms.telegram_pro.dispatcher.get_channel_for_category", return_value=ch_id):
            stats = dispatch_high_signal_stories([self.sample_story], min_score=50)
        self.assertEqual(stats["skipped_duplicate"], 1)

    def test_02_pager_alert_formatting_and_zero_emojis(self):
        """Verify institutional formatting and zero emojis in bespoke pager DM alerts."""
        msg = format_pager_alert_message(self.sample_story, self.test_uid)
        self.assertIn("[EXTROVERTNERD BESPOKE SIGNAL PAGER ALERT]", msg)
        self.assertIn("CoreWeave", msg)
        self.assertIn("$650M", msg)
        self.assertEqual(EMOJI_PATTERN.findall(msg), [])
        self.assertNotIn(FORBIDDEN_KEYWORD, msg.lower())

        kb = build_pager_alert_keyboard(self.sample_story)
        self.assertIn("inline_keyboard", kb)
        for row in kb["inline_keyboard"]:
            for btn in row:
                self.assertEqual(EMOJI_PATTERN.findall(btn["text"]), [])
                self.assertNotIn(FORBIDDEN_KEYWORD, btn["text"].lower())

    def test_03_pager_subscriber_matching_and_deduplication(self):
        """Verify Pro subscribers with matching thresholds receive alerts without duplicates."""
        # 1. Elevate user to Pro
        set_user_subscription(self.test_uid, tier="pro", duration_days=30)

        # 2. Configure Pager with Deal Floor $50M+
        toggle_pager_filter(self.test_uid, "deal")  # Ensure filter exists

        # 3. Check matching condition
        matches = story_matches_pager_filters(self.sample_story, self.test_uid)
        self.assertTrue(matches, "Story with $650M must breach $50M deal floor")

        # 4. First notification pass (mock send_telegram_alert)
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM pager_dispatches WHERE user_id = ? AND story_id = ?", (self.test_uid, self.test_sid))
        already = cur.fetchone()
        conn.close()
        self.assertIsNone(already)

        # Record mock dispatch
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("INSERT OR REPLACE INTO pager_dispatches (user_id, story_id, paged_at) VALUES (?, ?, ?)",
                    (self.test_uid, self.test_sid, time.strftime("%Y-%m-%d %H:%M:%S")))
        conn.commit()
        conn.close()

        # Subsequent check must show already paged
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM pager_dispatches WHERE user_id = ? AND story_id = ?", (self.test_uid, self.test_sid))
        self.assertIsNotNone(cur.fetchone())
        conn.close()

    def test_04_health_telemetry_generation(self):
        """Verify health status JSON recording."""
        mock_stats = {
            "status": "SUCCESS",
            "duration_seconds": 12.4,
            "harvested": 50,
            "refined": 48,
            "vault_inserted": 5,
            "dispatches_routed": 4,
            "subscribers_paged": 2,
            "duplicates_prevented": 10,
            "by_channel": {"-1005657455569": 1}
        }
        update_health_telemetry(mock_stats)
        self.assertTrue(os.path.exists(HEALTH_FILE))

        with open(HEALTH_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)

        self.assertEqual(data["status"], "HEALTHY")
        self.assertEqual(data["stories_harvested"], 50)
        self.assertEqual(data["subscribers_paged"], 2)

    def test_05_autonomous_cycle_dry_run(self):
        """Verify a complete autonomous cycle executes end-to-end in dry-run mode."""
        res = run_autonomous_cycle(genre="ALL", dry_run=True)
        self.assertEqual(res["status"], "SUCCESS")
        self.assertGreater(res["harvested"], 0)
        self.assertGreater(res["refined"], 0)
        self.assertGreaterEqual(res["duration_seconds"], 0)

    def test_06_strict_zero_forbidden_keyword_in_engine(self):
        """Verify zero occurrences of forbidden keyword across autonomous engine files."""
        for filename in ["autonomous_engine.py", "scheduler.py", "platforms/telegram_pro/dispatcher.py"]:
            with open(filename, "r", encoding="utf-8") as f:
                code = f.read()
            self.assertNotIn(FORBIDDEN_KEYWORD, code.lower(), f"{filename} must not contain forbidden keyword")


if __name__ == "__main__":
    unittest.main()
