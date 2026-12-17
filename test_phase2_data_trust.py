"""
Phase 2 Data Trust Regression Suite for ExtrovertNerd (News_gen_new).
Verifies: source-link enforcement at vault/API/RSS/JSON/Telegram/Twitter boundaries,
removal of raw_json leaks and long-summary bypasses, clean sitemap filtering of
unapproved ledger claims, and elimination of synthetic credibility/metric text.
"""

import atexit
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

_TMP_DIR = tempfile.mkdtemp(prefix="en_phase2_trust_")
os.environ.setdefault("EXTROVERTNERD_DATA_DIR", _TMP_DIR)
os.environ.setdefault("LOCAL_TEST_MODE", "true")
os.environ.setdefault("ENV", "dev")
atexit.register(shutil.rmtree, _TMP_DIR, True)

from fastapi.testclient import TestClient  # noqa: E402

import api  # noqa: E402
import collectors  # noqa: E402
import data_refiner  # noqa: E402
import morning_pulse_engine  # noqa: E402
import scraper  # noqa: E402
import vault  # noqa: E402
import visual_harvester  # noqa: E402
from platforms.telegram_pro import conviction_engine, interrogate_engine, perspective_engine, saga_stepper, share_sheet  # noqa: E402
from platforms.twitter import generator as tw_gen  # noqa: E402


class TestExtrovertNerdPhase2DataTrust(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        vault.init_vault()
        cls.client = TestClient(api.app)

    def test_01_vault_rejects_sourceless_stories_and_caps_raw_json(self):
        # 1. Missing/invalid links must not enter stories table
        saved_bad = vault.save_stories_to_vault([
            {"id": "p2_nolink_1", "title": "Sourceless Item Should Be Skipped", "summary": "Missing URL.", "link": ""},
            {"id": "p2_jslink_1", "title": "Javascript URL Should Be Skipped", "summary": "Bad scheme.", "link": "javascript:alert(1)"},
            {"id": "p2_hashlink_1", "title": "Hash Link Should Be Skipped", "summary": "Relative hash.", "link": "#"},
        ])
        self.assertEqual(saved_bad["inserted"], 0)

        # 2. Curated visuals now ship valid https source links
        for item in visual_harvester.fetch_curated_tech_visuals():
            self.assertTrue(item["link"].startswith("https://"))

        # 3. Valid story caps summary inside raw_json, drops raw_text, and API strips raw_json
        long_summary = " ".join(["Word"] * 120) + "."
        vault.save_stories_to_vault([{
            "id": "p2_valid_1",
            "title": "Nvidia Releases Next-Gen Compiler Stack",
            "summary": long_summary,
            "raw_text": "FULL COPIED ARTICLE BODY DO NOT EXPOSE",
            "link": "https://developer.nvidia.com/blog/compiler-stack",
            "source": "NVIDIA Blog",
            "category": "AI",
            "virality_score": 91,
        }])

        conn = vault.get_db_connection()
        row = conn.execute("SELECT summary, raw_json FROM stories WHERE id = 'p2_valid_1'").fetchone()
        conn.close()
        self.assertLessEqual(len(row["summary"].split()), 60)
        stored_raw = json.loads(row["raw_json"])
        self.assertNotIn("raw_text", stored_raw)
        self.assertLessEqual(len(stored_raw["summary"].split()), 60)

        r_story = self.client.get("/api/v1/stories/p2_valid_1")
        self.assertEqual(r_story.status_code, 200)
        data = r_story.json()
        self.assertNotIn("raw_json", data)
        self.assertEqual(data["link"], "https://developer.nvidia.com/blog/compiler-stack")
        self.assertNotIn("independent wire telemetry", data["signal_vs_reality"]["evidence"].lower())

        # RSS includes original external source URL & publisher
        r_rss = self.client.get("/rss.xml")
        self.assertEqual(r_rss.status_code, 200)
        self.assertIn("https://developer.nvidia.com/blog/compiler-stack", r_rss.text)

    def test_02_summary_caps_and_cleaner_loop(self):
        # Single giant unpunctuated sentence truncated cleanly to max_words
        huge = " ".join([f"token{i}" for i in range(150)]) + "."
        short = collectors.finalize_complete_summary(huge, title="Fallback Title", max_words=25)
        self.assertLessEqual(len(short.split()), 25)

        # scraper.clean_summary_text drops "Read more" sentence instead of passing raw text
        cleaned = scraper.clean_summary_text("Anthropic shipped Claude updates for developers today. Read more at our partner site now.")
        self.assertNotIn("Read more", cleaned)

        # data_refiner truncates long og_description
        long_og = " ".join([f"ogword{i}" for i in range(140)]) + "."
        with patch("data_refiner.fetch_og_article_metadata", return_value={"og_description": long_og, "og_image": ""}):
            refined = data_refiner.refine_single_story(
                {"title": "Test OG Refiner", "summary": "...", "link": "https://example.com/og"},
                fetch_remote=True,
                ensure_visual=False,
            )
        self.assertLessEqual(len(refined["summary"].split()), 60)

    def test_03_sitemap_excludes_unapproved_ledger_claims_and_untracked_entities(self):
        ledger_db = os.path.join(_TMP_DIR, "sitemap_trust_ledger.db")
        conn = sqlite3.connect(ledger_db)
        conn.executescript("""
            CREATE TABLE entities (id INTEGER PRIMARY KEY, slug TEXT, name TEXT, country TEXT, entity_type TEXT, tracked INTEGER);
            CREATE TABLE entity_claims (id INTEGER PRIMARY KEY, entity_id INTEGER, claim_date TEXT, created_at TEXT, review_status TEXT, supersedes_id INTEGER);
            INSERT INTO entities VALUES (1, 'approvedco', 'ApprovedCo', 'US', 'lab', 1);
            INSERT INTO entities VALUES (2, 'queuedco', 'QueuedCo', 'US', 'lab', 0);
            INSERT INTO entity_claims VALUES (101, 1, '2026-01-01', '2026-01-01', 'approved', NULL);
            INSERT INTO entity_claims VALUES (102, 1, '2026-01-02', '2026-01-02', 'proposed', NULL);
            INSERT INTO entity_claims VALUES (103, 1, '2026-01-03', '2026-01-03', 'rejected', NULL);
            INSERT INTO entity_claims VALUES (104, 2, '2026-01-04', '2026-01-04', 'approved', NULL);
        """)
        conn.commit()
        conn.close()

        with patch("api._resolve_ledger_db_path", return_value=ledger_db):
            sm = self.client.get("/sitemap.xml")
        self.assertEqual(sm.status_code, 200)
        self.assertIn("/ledger/entity/approvedco", sm.text)
        self.assertIn("/ledger/claim/101", sm.text)
        self.assertNotIn("/ledger/entity/queuedco", sm.text)
        self.assertNotIn("/ledger/claim/102", sm.text)
        self.assertNotIn("/ledger/claim/103", sm.text)
        self.assertNotIn("/ledger/claim/104", sm.text)

    def test_04_no_synthetic_votes_metrics_milestones_or_bot_source_links(self):
        # 1. Zero-vote story has real 0 counts, not synthetic +12/+2 or 88% (42)
        stats = conviction_engine.get_conviction_stats("nonexistent_vote_story")
        self.assertEqual(stats["total_votes"], 0)
        self.assertEqual(stats["signal_count"], 0)
        kb = perspective_engine.build_perspective_keyboard({"id": "nonexistent_vote_story", "title": "T", "link": ""})
        kb_str = json.dumps(kb)
        self.assertNotIn("88% (42)", kb_str)
        self.assertNotIn("Source Wire", kb_str)

        # 2. Morning pulse has no hardcoded 98.4% Verified
        digest = morning_pulse_engine.generate_edition_digest([{"id": "mp_1", "title": "S", "summary": "Sum", "link": ""}], "morning")
        self.assertNotIn("98.4%", digest)
        self.assertNotIn("href='https://t.me/extrovertNerd_news_bot'", digest)

        # 3. Interrogation fallback has no fabricated 30%-65% or 25x-40x ARR numbers
        stack_fb = interrogate_engine._structured_fallback_vector({"title": "S", "summary": "Actual summary."}, "stack")
        self.assertNotIn("30% to 65%", stack_fb)
        moat_fb = interrogate_engine._structured_fallback_vector({"title": "S", "summary": "Actual summary."}, "moat")
        self.assertNotIn("25x and 40x ARR", moat_fb)

        # 4. Saga stepper does not invent 3 Milestone Verified chapters
        chapters = saga_stepper.get_story_arc_chapters("p2_valid_1")
        self.assertEqual(len(chapters), 1)
        self.assertNotIn("Milestone Verified", saga_stepper.format_saga_chapter_post("p2_valid_1"))

        # 5. Twitter teardown & Share sheet do not label bot URL as Direct Source Wire / Wire Source
        tweets = tw_gen.build_twitter_story_teardown({"id": "tw_nolink", "title": "Test Story", "summary": "S", "link": ""})
        self.assertNotIn("Direct Source Wire:\nhttps://t.me/extrovertNerd_news_bot", tweets[4])
        self.assertIn("https://t.me/extrovertNerd_news_bot", tweets[4])
        sh = share_sheet.build_share_payloads({"id": "sh_nolink", "title": "T", "summary": "S", "link": ""})
        self.assertNotIn("[Wire Source]", sh["markdown_snippet"])


if __name__ == "__main__":
    unittest.main()
