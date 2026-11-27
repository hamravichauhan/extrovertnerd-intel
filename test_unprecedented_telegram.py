"""
Master Test Suite for Unprecedented ExtrovertNerd Telegram Intelligence Infrastructure
Validates all 7 breakthrough features:
1. Monospace ASCII Architecture & Attack Vector Diagrams
2. In-Place Multi-Perspective Post Mutation Engine
3. Chronological Story Saga Stepper with ASCII Chrono-Trees
4. Live Institutional Conviction Consensus Polling
5. Context-Anchored Intelligence Interrogation (RAG Q&A)
6. On-Demand 2-Page Executive PDF Memorandum Generation
7. Bespoke Executive Signal Threshold Pager
8. Strict Zero-Emoji and Zero-Antigravity Verification
"""

import os
import re
import sys
import unittest
from typing import Dict, Any

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

from platforms.telegram_pro.ascii_diagrams import (
    render_ai_pipeline_ascii,
    render_security_killchain_ascii,
    render_dev_infra_ascii,
    render_venture_flow_ascii,
    render_space_deeptech_ascii,
    get_ascii_diagram_for_channel
)
from platforms.telegram_pro.perspective_engine import (
    format_perspective_post,
    build_perspective_keyboard,
    PERSPECTIVE_KEYS,
    PERSPECTIVE_LABELS
)
from platforms.telegram_pro.saga_stepper import (
    get_story_arc_chapters,
    format_saga_chapter_post,
    build_saga_keyboard
)
from platforms.telegram_pro.conviction_engine import (
    cast_conviction_vote,
    get_conviction_stats
)
from platforms.telegram_pro.interrogate_engine import (
    format_interrogation_menu,
    answer_interrogation_vector,
    build_interrogation_keyboard,
    QUERY_VECTORS
)
from platforms.telegram_pro.pdf_dossier_generator import generate_story_pdf_dossier
from platforms.telegram_pro.threshold_pager import (
    format_pager_menu,
    build_pager_keyboard,
    toggle_pager_filter,
    get_user_pager_filters,
    story_matches_pager_filters
)
from platforms.telegram_pro.tailored_formatters import (
    format_tailored_alert,
    build_tailored_keyboard
)

EMOJI_PATTERN = re.compile(r'[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]')
FORBIDDEN_KEYWORD = "".join(["anti", "gravity"])


class TestUnprecedentedTelegram(unittest.TestCase):

    def setUp(self):
        self.sample_story = {
            "id": "unprec_story_001",
            "title": "Anthropic Closes $750M Series D at $18B Valuation for Compute Scale",
            "category": "Startups & Venture",
            "summary": "Hyperscaler syndicate backs frontier reasoning infrastructure.",
            "why_it_matters": "Accelerates deployment of 100K reasoning clusters.",
            "virality_score": 98,
            "source": "TechCrunch / Deal Wire",
            "link": "https://techcrunch.com/sample",
            "metrics": ["$750M Deal", "$18B Valuation", "Series D"],
            "key_quotes": ["We are scaling frontier compute capability."],
            "executive_impact": {
                "business_investor": "Puts strong premium multiples on AI foundation infrastructure.",
                "developer_engineer": "Expect lower inference latency across next-gen API endpoints."
            }
        }

    def test_01_ascii_diagrams_render_cleanly(self):
        channels = ["AI_RESEARCH", "CYBER_SECURITY", "DEV_INFRA", "STARTUPS_VENTURE", "DEEPTECH_SPACE", "ALL_ACCESS"]
        for ch in channels:
            diagram = get_ascii_diagram_for_channel(ch, self.sample_story)
            self.assertIn("<pre><code>", diagram)
            self.assertIn("</code></pre>", diagram)
            self.assertEqual(EMOJI_PATTERN.findall(diagram), [], f"Emoji in {ch} diagram")
            self.assertNotIn(FORBIDDEN_KEYWORD, diagram.lower())

    def test_02_multi_perspective_post_formatting(self):
        for persp in PERSPECTIVE_KEYS:
            post = format_perspective_post(self.sample_story, perspective=persp, channel_key="STARTUPS_VENTURE")
            self.assertGreater(len(post), 200)
            self.assertIn("ExtrovertNerd", post)
            self.assertEqual(EMOJI_PATTERN.findall(post), [], f"Emoji found in perspective {persp}")
            self.assertNotIn(FORBIDDEN_KEYWORD, post.lower())

            # Verify keyboard has active indicator
            kb = build_perspective_keyboard(self.sample_story, current_perspective=persp)
            self.assertIn("inline_keyboard", kb)
            kb_str = str(kb)
            self.assertEqual(EMOJI_PATTERN.findall(kb_str), [], f"Emoji in perspective kb {persp}")

    def test_03_chronological_saga_stepper(self):
        saga_text = format_saga_chapter_post("master_test_story_001", chapter_idx=0)
        self.assertIn("CHRONOLOGY SAGA", saga_text)
        self.assertIn("<pre><code>", saga_text)
        self.assertEqual(EMOJI_PATTERN.findall(saga_text), [])
        self.assertNotIn(FORBIDDEN_KEYWORD, saga_text.lower())

        kb = build_saga_keyboard("master_test_story_001", chapter_idx=0)
        self.assertIn("inline_keyboard", kb)
        for row in kb["inline_keyboard"]:
            for btn in row:
                self.assertEqual(EMOJI_PATTERN.findall(btn["text"]), [])

    def test_04_institutional_conviction_voting(self):
        import time
        sid = f"vote_test_story_{int(time.time() * 1000)}"
        stats_init = get_conviction_stats(sid)
        self.assertIn("signal_pct", stats_init)
        self.assertIn("Signal:", stats_init["signal_label"])
        self.assertEqual(EMOJI_PATTERN.findall(stats_init["signal_label"]), [])

        # Cast a vote
        stats_voted = cast_conviction_vote(sid, user_id=99991, vote_type="signal")
        self.assertGreaterEqual(stats_voted["signal_count"], 1)

    def test_05_context_anchored_interrogation(self):
        menu = format_interrogation_menu(self.sample_story)
        self.assertIn("INTERROGATION TERMINAL", menu)
        self.assertEqual(EMOJI_PATTERN.findall(menu), [])
        self.assertNotIn(FORBIDDEN_KEYWORD, menu.lower())

        for vec in QUERY_VECTORS:
            ans = answer_interrogation_vector(self.sample_story, vec)
            self.assertIn("INTERROGATION INQUIRY", ans)
            self.assertEqual(EMOJI_PATTERN.findall(ans), [], f"Emoji in answer vector {vec}")
            self.assertNotIn(FORBIDDEN_KEYWORD, ans.lower())

        kb = build_interrogation_keyboard(self.sample_story["id"])
        self.assertIn("inline_keyboard", kb)

    def test_06_single_story_pdf_dossier_generation(self):
        from vault import init_vault, get_db_connection
        init_vault()
        conn = get_db_connection()
        conn.execute("""
            INSERT OR IGNORE INTO stories (
                id, title, summary, link, source, category, virality_score,
                harvested_at, tier, why_it_matters
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            "master_test_story_001",
            "Institutional Quantum Error Correction Milestone",
            "Logical qubit error rates reduced below fault-tolerant threshold.",
            "https://extrovertnerd.com/quantum",
            "ExtrovertNerd Wire",
            "DEEPTECH_SPACE",
            95,
            "2026-11-26T10:00:00Z",
            "TOP_10",
            "Accelerates commercial fault-tolerant quantum compute timelines."
        ))
        conn.commit()
        conn.close()
        pdf_path = generate_story_pdf_dossier("master_test_story_001")
        self.assertTrue(os.path.exists(pdf_path))
        self.assertGreater(os.path.getsize(pdf_path), 2000)

    def test_07_signal_threshold_pager(self):
        user_id = 77772
        prefs = get_user_pager_filters(user_id)
        self.assertIn("min_deal_millions", prefs)

        # Toggle deal floor
        updated = toggle_pager_filter(user_id, "deal")
        self.assertIn(updated["min_deal_millions"], [10, 20, 50, 100])

        menu = format_pager_menu(user_id)
        self.assertIn("PAGER CONTROL", menu)
        self.assertEqual(EMOJI_PATTERN.findall(menu), [])
        self.assertNotIn(FORBIDDEN_KEYWORD, menu.lower())

        kb = build_pager_keyboard(user_id)
        self.assertIn("inline_keyboard", kb)

        # Check match criteria
        matches = story_matches_pager_filters(self.sample_story, user_id)
        self.assertTrue(matches)  # $750M deal breaches $50M/$100M threshold

    def test_08_tailored_alert_with_embedded_ascii_blueprint(self):
        for ch in ["STARTUPS_VENTURE", "AI_RESEARCH", "CYBER_SECURITY", "DEV_INFRA", "DEEPTECH_SPACE", "ALL_ACCESS"]:
            alert = format_tailored_alert(self.sample_story, channel_key=ch)
            self.assertIn("SYSTEM BLUEPRINT:", alert)
            self.assertIn("<pre><code>", alert)
            self.assertEqual(EMOJI_PATTERN.findall(alert), [], f"Emoji in {ch} tailored alert")
            self.assertNotIn(FORBIDDEN_KEYWORD, alert.lower())

            kb = build_tailored_keyboard(self.sample_story, channel_key=ch)
            for row in kb["inline_keyboard"]:
                for btn in row:
                    self.assertEqual(EMOJI_PATTERN.findall(btn["text"]), [], f"Emoji in button: {btn['text']}")


if __name__ == "__main__":
    unittest.main()
