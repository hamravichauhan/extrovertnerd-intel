"""
Automated Test Suite for Tailored Channel Briefings & On-Demand Sector Analysis
Validates:
1. Tailored alert formatting for each of the 6 specialized channels.
2. Tailored inline keyboards with on-demand Day & Month analysis triggers.
3. Domain-specific visual social card generation with custom themes.
4. On-demand sector analysis engine (Daily Memorandums & 30-Day Historical Trend reports).
5. Strict brand compliance (100% ExtrovertNerd).
"""

import os
import sys
import unittest
from PIL import Image

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

from platforms.telegram_pro.tailored_formatters import (
    format_tailored_alert,
    build_tailored_keyboard,
    extract_domain_metrics,
    CHANNEL_PROFILES
)
from platforms.telegram_pro.visual_card import generate_briefing_card
from analysis_engine import (
    generate_day_analysis,
    generate_month_analysis,
    normalize_genre
)


FORBIDDEN_KEYWORD = "".join(["anti", "gravity"])


class TestTailoredChannels(unittest.TestCase):

    def setUp(self):
        self.sample_story = {
            "id": "story_tailor_999",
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

    def test_01_all_channels_have_profiles(self):
        expected_channels = [
            "STARTUPS_VENTURE",
            "AI_RESEARCH",
            "CYBER_SECURITY",
            "DEV_INFRA",
            "DEEPTECH_SPACE",
            "ALL_ACCESS"
        ]
        for key in expected_channels:
            self.assertIn(key, CHANNEL_PROFILES)
            profile = CHANNEL_PROFILES[key]
            self.assertIn("header_tag", profile)
            self.assertIn("day_button", profile)
            self.assertIn("month_button", profile)
            self.assertIn("metric_title", profile)
            self.assertIn("section_1_title", profile)
            self.assertIn("section_2_title", profile)
            self.assertIn("section_3_title", profile)

    def test_02_startups_tailored_format(self):
        alert = format_tailored_alert(self.sample_story, channel_key="STARTUPS_VENTURE")
        self.assertIn("STARTUPS & VENTURE WIRE", alert)
        self.assertIn("DEAL & VALUATION METRICS", alert)
        self.assertIn("THE COMPANY & CORE THESIS", alert)
        self.assertIn("DISRUPTED INCUMBENTS & COMPETITIVE MOAT", alert)
        self.assertIn("ExtrovertNerd", alert)
        self.assertNotIn(FORBIDDEN_KEYWORD, alert.lower())

    def test_03_cybersecurity_tailored_format(self):
        sec_story = dict(self.sample_story)
        sec_story["category"] = "Cybersecurity & Threats"
        sec_story["title"] = "Critical OpenSSH RCE Zero-Day Disclosed with CVSS 9.8 Score"
        sec_story["metrics"] = ["CVSS 9.8 Critical", "CVE-2026-9911", "Zero-Day"]
        alert = format_tailored_alert(sec_story, channel_key="CYBER_SECURITY")
        self.assertIn("CRITICAL CVE & ZERO-DAY RADAR", alert)
        self.assertIn("CVSS & VULNERABILITY METRICS", alert)
        self.assertIn("EXPLOIT MECHANICS & ROOT CAUSE", alert)
        self.assertNotIn(FORBIDDEN_KEYWORD, alert.lower())

    def test_04_ai_tailored_format(self):
        ai_story = dict(self.sample_story)
        ai_story["category"] = "AI & Innovation"
        ai_story["title"] = "DeepSeek-V3 671B MoE Architecture Released with FP8 Inference"
        ai_story["metrics"] = ["671B Parameters", "FP8 Scaling", "70% Latency Cut"]
        alert = format_tailored_alert(ai_story, channel_key="AI_RESEARCH")
        self.assertIn("FRONTIER AI & MODEL DISPATCH", alert)
        self.assertIn("COMPUTE & BENCHMARK SPECS", alert)
        self.assertIn("ARCHITECTURAL INNOVATION", alert)
        self.assertNotIn(FORBIDDEN_KEYWORD, alert.lower())

    def test_05_dev_infra_tailored_format(self):
        dev_story = dict(self.sample_story)
        dev_story["category"] = "Dev & Infrastructure"
        dev_story["title"] = "Rust-based eBPF Network Proxy Slashes p99 Latency to 1.2ms"
        dev_story["metrics"] = ["Rust / eBPF", "p99 1.2ms", "+3500 Stars"]
        alert = format_tailored_alert(dev_story, channel_key="DEV_INFRA")
        self.assertIn("CLOUD & DEV INFRASTRUCTURE WIRE", alert)
        self.assertIn("STACK & BENCHMARK METRICS", alert)
        self.assertIn("ARCHITECTURAL SHIFT", alert)
        self.assertNotIn(FORBIDDEN_KEYWORD, alert.lower())

    def test_06_space_tailored_format(self):
        space_story = dict(self.sample_story)
        space_story["category"] = "Space & Deep Tech"
        space_story["title"] = "SpaceX Starship Completes Orbital Insertion with 150t Payload"
        space_story["metrics"] = ["Orbit: LEO", "150 Metric Tons", "Starship"]
        alert = format_tailored_alert(space_story, channel_key="DEEPTECH_SPACE")
        self.assertIn("SPACETECH & QUANTUM FRONTIER", alert)
        self.assertIn("MISSION & PHYSICS METRICS", alert)
        self.assertIn("MISSION & TRIAL MILESTONE", alert)
        self.assertNotIn(FORBIDDEN_KEYWORD, alert.lower())

    def test_07_tailored_keyboards(self):
        for key in CHANNEL_PROFILES:
            kb = build_tailored_keyboard(self.sample_story, channel_key=key)
            self.assertIn("inline_keyboard", kb)
            row_0 = kb["inline_keyboard"][0]
            self.assertEqual(len(row_0), 2)
            day_btn, month_btn = row_0[0], row_0[1]
            self.assertIn("req_day_", day_btn["url"])
            self.assertIn("req_month_", month_btn["url"])

    def test_08_domain_visual_cards(self):
        for key in ["STARTUPS_VENTURE", "AI_RESEARCH", "CYBER_SECURITY", "DEV_INFRA", "DEEPTECH_SPACE", "ALL_ACCESS"]:
            card_path = generate_briefing_card(self.sample_story, channel_key=key)
            self.assertTrue(os.path.exists(card_path))
            with Image.open(card_path) as img:
                self.assertEqual(img.size, (1200, 675))

    def test_09_on_demand_day_analysis(self):
        for key in ["STARTUPS_VENTURE", "AI_RESEARCH", "CYBER_SECURITY", "DEV_INFRA", "DEEPTECH_SPACE", "ALL_ACCESS"]:
            report = generate_day_analysis(key)
            self.assertIn("EXTROVERTNERD", report)
            self.assertGreater(len(report), 150)
            self.assertNotIn(FORBIDDEN_KEYWORD, report.lower())

    def test_10_on_demand_month_analysis(self):
        for key in ["STARTUPS_VENTURE", "AI_RESEARCH", "CYBER_SECURITY", "ALL_ACCESS"]:
            report = generate_month_analysis(key)
            self.assertIn("EXTROVERTNERD", report)
            self.assertIn("30-DAY", report)
            self.assertGreater(len(report), 150)
            self.assertNotIn(FORBIDDEN_KEYWORD, report.lower())

    def test_11_zero_emojis_across_all_tailored_channels(self):
        import re
        emoji_pattern = re.compile(r'[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]')
        for key in ["STARTUPS_VENTURE", "AI_RESEARCH", "CYBER_SECURITY", "DEV_INFRA", "DEEPTECH_SPACE", "ALL_ACCESS"]:
            alert = format_tailored_alert(self.sample_story, channel_key=key)
            self.assertEqual(emoji_pattern.findall(alert), [], f"Emoji found in alert for {key}")

            kb = build_tailored_keyboard(self.sample_story, channel_key=key)
            for row in kb["inline_keyboard"]:
                for btn in row:
                    self.assertEqual(emoji_pattern.findall(btn["text"]), [], f"Emoji found in button {btn['text']} for {key}")

            day_rep = generate_day_analysis(key)
            self.assertEqual(emoji_pattern.findall(day_rep), [], f"Emoji found in day analysis for {key}")

            month_rep = generate_month_analysis(key)
            self.assertEqual(emoji_pattern.findall(month_rep), [], f"Emoji found in month analysis for {key}")


if __name__ == "__main__":
    unittest.main()
