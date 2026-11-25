"""
Master Automated Verification Suite for Advanced News Briefing Sharing Engine
Validates:
1. Spoken Audio Voice Briefing & Podcast Narration Engine
2. Dark-Mode 1200x675 Visual Social Card Generator
3. Omni-Platform 1-Tap Share Sheet Engine
4. Multi-Perspective Briefing Switcher (30s Scan | Deep Teardown | Market Impact)
5. Live Community Reaction & Consensus Polling Engine
6. Morning Pulse Front-Page Digest Synthesizer
"""

import os
import sys
import unittest
from PIL import Image

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

from platforms.telegram_pro.audio_narrator import (
    clean_for_speech,
    synthesize_story_audio,
    synthesize_daily_briefing_audio,
    is_synthesis_available
)
from platforms.telegram_pro.visual_card import generate_briefing_card
from platforms.telegram_pro.share_sheet import build_share_payloads, build_share_sheet_keyboard
from bot_service import (
    render_briefing_perspective,
    toggle_story_reaction,
    get_story_reactions,
    init_bot_db
)
from morning_pulse_engine import generate_morning_pulse_digest


FORBIDDEN_KEYWORD = "".join(["anti", "gravity"])


class TestAdvancedBriefingSharing(unittest.TestCase):

    def setUp(self):
        init_bot_db()
        self.sample_story = {
            "id": "story_test_share_001",
            "title": "DeepSeek-V3 Architecture Reduces FP8 Latency by 70% with $10B Scale",
            "category": "AI Research",
            "summary": "Novel multi-head latent attention cuts KV cache memory footprint drastically.",
            "why_it_matters": "Enables hyperscalers to deploy 100K context models at 1/4th the operational cost.",
            "virality_score": 98,
            "source": "arXiv / AI Lab Wire",
            "link": "https://arxiv.org/abs/test.001",
            "metrics": ["$10B Scale", "70% Latency Cut", "100K Context"],
            "key_quotes": ["This sets a new frontier for open-source AI models."],
            "executive_impact": {
                "developer_engineer": "Migrate inference clusters to FP8 quantization kernels.",
                "business_investor": "Puts strong margin pressure on closed proprietary API vendors."
            }
        }

    def test_01_clean_for_speech(self):
        raw = "<b>Anthropic</b> raised $750M at an $18B valuation to patch CVE-2026-9921 with 99.9% accuracy!"
        cleaned = clean_for_speech(raw)
        self.assertNotIn("<b>", cleaned)
        self.assertIn("million dollars", cleaned)
        self.assertIn("billion dollars", cleaned)
        self.assertIn("percent", cleaned)

    def test_02_audio_narration_synthesis(self):
        if not is_synthesis_available():
            self.skipTest("TTS tools not installed in this environment")
        mp3_path = synthesize_story_audio(self.sample_story)
        self.assertIsNotNone(mp3_path)
        self.assertTrue(os.path.exists(mp3_path))
        self.assertGreater(os.path.getsize(mp3_path), 5000)

    def test_03_visual_social_card_generation(self):
        card_path = generate_briefing_card(self.sample_story)
        self.assertTrue(os.path.exists(card_path))
        self.assertGreater(os.path.getsize(card_path), 20000)

        # Verify image dimensions
        with Image.open(card_path) as img:
            self.assertEqual(img.size, (1200, 675))

    def test_04_omni_share_payloads(self):
        payloads = build_share_payloads(self.sample_story)
        self.assertIn("telegram_url", payloads)
        self.assertIn("twitter_url", payloads)
        self.assertIn("linkedin_url", payloads)
        self.assertIn("whatsapp_url", payloads)
        self.assertIn("markdown_snippet", payloads)
        self.assertTrue(payloads["telegram_url"].startswith("https://t.me/share/url"))
        self.assertTrue(payloads["twitter_url"].startswith("https://twitter.com/intent/tweet"))

    def test_05_share_sheet_keyboard(self):
        kb = build_share_sheet_keyboard(self.sample_story)
        self.assertIn("inline_keyboard", kb)
        self.assertGreaterEqual(len(kb["inline_keyboard"]), 3)

    def test_06_multi_perspective_briefing(self):
        scan_view = render_briefing_perspective(self.sample_story, perspective="scan")
        deep_view = render_briefing_perspective(self.sample_story, perspective="deep")
        mkt_view = render_briefing_perspective(self.sample_story, perspective="mkt")

        self.assertIn("EXECUTIVE 30-SEC BRIEFING", scan_view)
        self.assertIn("TECHNICAL TEARDOWN", deep_view)
        self.assertIn("MARKET, VC VALUATIONS", mkt_view)
        self.assertIn("ExtrovertNerd", scan_view)
        self.assertNotIn(FORBIDDEN_KEYWORD, scan_view.lower())
        self.assertNotIn(FORBIDDEN_KEYWORD, deep_view.lower())

    def test_07_live_reaction_polling(self):
        sid = "story_test_share_001"
        uid = 999888777

        # Add reaction
        added, counts = toggle_story_reaction(sid, uid, "fire")
        self.assertTrue(added)
        self.assertGreaterEqual(counts["fire"], 1)

        # Remove reaction (toggle)
        added, counts = toggle_story_reaction(sid, uid, "fire")
        self.assertFalse(added)

    def test_08_morning_pulse_front_page(self):
        pulse = generate_morning_pulse_digest([self.sample_story])
        self.assertIn("EXTROVERTNERD MORNING PULSE", pulse)
        self.assertIn("MACRO TECH TELEMETRY", pulse)
        self.assertIn("THE BIG STORIES YOU MUST KNOW TODAY", pulse)
        self.assertNotIn(FORBIDDEN_KEYWORD, pulse.lower())


if __name__ == "__main__":
    unittest.main()
