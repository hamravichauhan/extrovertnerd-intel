"""
Comprehensive Institutional Verification Suite: ExtrovertNerd Freemium Monetization Engine
Tests:
1. Database initialization and user subscription status defaults.
2. Free tier feature gatekeeping (PDF, Pager, 30-day Macro Analysis blocked).
3. Free tier daily interrogation quota (3 free queries/day limit).
4. Instant elevation to Pro via subscription engine (30 days validity).
5. Pro tier unlimited access across all institutional capabilities.
6. Subscription expiration handling.
7. Daily interrogation query auto-reset on date transition.
8. Paywall card and keyboard institutional format integrity.
9. ZERO EMOJIS verification across all subscription & paywall outputs.
10. ZERO FORBIDDEN KEYWORD verification.
"""

import re
import unittest
import time
from datetime import datetime, timedelta, timezone

from platforms.telegram_pro.subscription_engine import (
    init_subscription_db,
    get_user_subscription,
    set_user_subscription,
    increment_user_query_count,
    check_feature_access,
    format_paywall_card,
    build_paywall_keyboard,
    FREE_DAILY_QUERY_LIMIT,
    PRO_STARS_PRICE
)
from vault import get_db_connection

EMOJI_PATTERN = re.compile(r'[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]')
FORBIDDEN_KEYWORD = "".join(["anti", "gravity"])


class TestFreemiumMonetization(unittest.TestCase):

    def setUp(self):
        init_subscription_db()
        self.test_user_id = int(time.time() * 1000) % 1000000000

    def test_01_free_tier_defaults(self):
        """Verify new users automatically start on free tier with 0 queries."""
        sub = get_user_subscription(self.test_user_id)
        self.assertEqual(sub["tier"], "free")
        self.assertFalse(sub["is_pro"])
        self.assertEqual(sub["queries_used_today"], 0)
        self.assertEqual(sub["status"], "active")

    def test_02_free_tier_gatekeeping(self):
        """Verify locked capabilities are rejected for free users."""
        for feat in ["pager", "pdf", "month_analysis"]:
            access = check_feature_access(self.test_user_id, feat)
            self.assertFalse(access["granted"], f"Feature {feat} must be locked for free tier")
            self.assertEqual(access["tier"], "free")
            self.assertIn("Pro", access["reason"])

    def test_03_free_tier_interrogation_quota(self):
        """Verify free tier gets exactly 3 queries per day then gets blocked."""
        # Query 1
        acc1 = check_feature_access(self.test_user_id, "ask")
        self.assertTrue(acc1["granted"])
        self.assertEqual(acc1["remaining_queries"], 3)
        increment_user_query_count(self.test_user_id)

        # Query 2
        acc2 = check_feature_access(self.test_user_id, "ask")
        self.assertTrue(acc2["granted"])
        self.assertEqual(acc2["remaining_queries"], 2)
        increment_user_query_count(self.test_user_id)

        # Query 3
        acc3 = check_feature_access(self.test_user_id, "ask")
        self.assertTrue(acc3["granted"])
        self.assertEqual(acc3["remaining_queries"], 1)
        increment_user_query_count(self.test_user_id)

        # Query 4 (Must be blocked)
        acc4 = check_feature_access(self.test_user_id, "ask")
        self.assertFalse(acc4["granted"])
        self.assertEqual(acc4["remaining_queries"], 0)
        self.assertIn("exhausted", acc4["reason"].lower())

    def test_04_pro_elevation_and_unlimited_access(self):
        """Verify elevation to Pro tier unlocks all features unconditionally."""
        elevated = set_user_subscription(
            self.test_user_id,
            tier="pro",
            duration_days=30,
            payment_id="STARS_TEST_TX_9999",
            username="institutional_trader"
        )
        self.assertTrue(elevated["is_pro"])
        self.assertEqual(elevated["tier"], "pro")

        # Check all features are now unlocked
        for feat in ["pager", "pdf", "month_analysis", "ask"]:
            access = check_feature_access(self.test_user_id, feat)
            self.assertTrue(access["granted"], f"Pro subscriber must have access to {feat}")
            self.assertEqual(access["tier"], "pro")
            if feat == "ask":
                self.assertEqual(access["remaining_queries"], "Unlimited")

    def test_05_expiration_handling(self):
        """Verify expired Pro subscriptions automatically downgrade to free tier."""
        user_id = self.test_user_id + 1
        now = datetime.now(timezone.utc)
        past_str = (now - timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")

        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO user_subscriptions (user_id, tier, status, expires_at, created_at)
            VALUES (?, 'pro', 'active', ?, ?)
        """, (user_id, past_str, past_str))
        conn.commit()
        conn.close()

        sub = get_user_subscription(user_id)
        self.assertEqual(sub["tier"], "free")
        self.assertFalse(sub["is_pro"])

        access = check_feature_access(user_id, "pdf")
        self.assertFalse(access["granted"])

    def test_06_daily_quota_date_reset(self):
        """Verify daily interrogation counter resets when day changes."""
        user_id = self.test_user_id + 2
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO user_subscriptions (user_id, tier, status, queries_used_today, last_query_date, created_at)
            VALUES (?, 'free', 'active', 3, '2020-01-01', '2020-01-01 00:00:00')
        """, (user_id,))
        conn.commit()
        conn.close()

        # Reading subscription on a new day resets queries to 0
        sub = get_user_subscription(user_id)
        self.assertEqual(sub["queries_used_today"], 0)

        # Access to interrogation is restored
        access = check_feature_access(user_id, "ask")
        self.assertTrue(access["granted"])
        self.assertEqual(access["remaining_queries"], 3)

    def test_07_paywall_card_and_keyboard(self):
        """Verify institutional formatting of paywall cards and keyboards."""
        card = format_paywall_card("Bespoke Signal Pager", self.test_user_id)
        self.assertIn("[EXTROVERTNERD PRO INTELLIGENCE ACCESS REQUIRED]", card)
        self.assertIn("500 Stars", card)
        self.assertIn("$29.00 USD", card)
        self.assertIn("Bespoke Signal Pager", card)
        self.assertIn("Executive PDF Memorandums", card)
        self.assertIn("Unlimited Interrogation", card)

        kb = build_paywall_keyboard(self.test_user_id)
        self.assertIn("inline_keyboard", kb)
        buttons = [btn["text"] for row in kb["inline_keyboard"] for btn in row]
        self.assertTrue(any("500 Stars" in b for b in buttons))
        self.assertTrue(any("$29/mo" in b for b in buttons))

    def test_08_strict_zero_emojis(self):
        """Verify zero emojis in subscription cards, error messages, and keyboards."""
        card = format_paywall_card("Executive PDF Dossier", self.test_user_id)
        self.assertIsNone(EMOJI_PATTERN.search(card), "Paywall card must contain zero emojis")

        kb = build_paywall_keyboard(self.test_user_id)
        for row in kb["inline_keyboard"]:
            for btn in row:
                self.assertIsNone(EMOJI_PATTERN.search(btn["text"]), f"Button text '{btn['text']}' contains emojis")

    def test_09_strict_zero_forbidden_keyword(self):
        """Verify zero occurrences of forbidden keyword in subscription engine and output."""
        card = format_paywall_card("Executive PDF Dossier", self.test_user_id)
        self.assertNotIn(FORBIDDEN_KEYWORD, card.lower())

        with open("platforms/telegram_pro/subscription_engine.py", "r", encoding="utf-8") as f:
            code = f.read()
        self.assertNotIn(FORBIDDEN_KEYWORD, code.lower(), "subscription_engine.py must not contain forbidden keyword")


if __name__ == "__main__":
    unittest.main()
