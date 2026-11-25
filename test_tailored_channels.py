"""
Automated Test Suite for Tailored Channel Briefings & On-Demand Sector Analysis
Validates:
1. Tailored alert formatting for each of the 6 specialized channels.
2. Tailored inline keyboards with on-demand Day & Month analysis triggers.
3. On-demand sector analysis engine (Daily Memorandums & 30-Day Historical Trend reports).
4. Strict brand compliance (100% ExtrovertNerd).
"""

import os
import sys
import unittest

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

from platforms.telegram_pro.tailored_formatters import (
    format_tailored_alert,
    build_tailored_keyboard,
    CHANNEL_PROFILES
)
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

    def test_02_startups_tailored_format(self):
        alert = format_tailored_alert(self.sample_story, channel_key="STARTUPS_VENTURE")
        self.assertIn("STARTUPS & VENTURE WIRE", alert)
        self.assertIn("DEAL & VALUATION METRICS", alert)
        self.assertIn("MARKET DISRUPTION & COMPETITIVE SHIFT", alert)
        self.assertIn("ExtrovertNerd", alert)
        self.assertNotIn(FORBIDDEN_KEYWORD, alert.lower())

    def test_03_cybersecurity_tailored_format(self):
        sec_story = dict(self.sample_story)
        sec_story["category"] = "Cybersecurity & Threats"
        sec_story["metrics"] = ["CVSS 9.8 Critical", "CVE-2026-9911", "Zero-Day"]
        alert = format_tailored_alert(sec_story, channel_key="CYBER_SECURITY")
        self.assertIn("CRITICAL CVE & ZERO-DAY RADAR", alert)
        self.assertIn("CVSS & VULNERABILITY METRICS", alert)
        self.assertIn("DEFENSE & MITIGATION ACTION", alert)
        self.assertNotIn(FORBIDDEN_KEYWORD, alert.lower())

    def test_04_ai_tailored_format(self):
        ai_story = dict(self.sample_story)
        ai_story["category"] = "AI & Innovation"
        ai_story["metrics"] = ["671B Parameters", "FP8 Scaling", "70% Latency Cut"]
        alert = format_tailored_alert(ai_story, channel_key="AI_RESEARCH")
        self.assertIn("FRONTIER AI & MODEL DISPATCH", alert)
        self.assertIn("COMPUTE & BENCHMARK SPECS", alert)
        self.assertNotIn(FORBIDDEN_KEYWORD, alert.lower())

    def test_05_tailored_keyboards(self):
        for key in CHANNEL_PROFILES:
            kb = build_tailored_keyboard(self.sample_story, channel_key=key)
            self.assertIn("inline_keyboard", kb)
            row_0 = kb["inline_keyboard"][0]
            self.assertEqual(len(row_0), 2)
            # Verify deep links contain req_day_ and req_month_
            day_btn, month_btn = row_0[0], row_0[1]
            self.assertIn("req_day_", day_btn["url"])
            self.assertIn("req_month_", month_btn["url"])

    def test_06_on_demand_day_analysis(self):
        for key in ["STARTUPS_VENTURE", "AI_RESEARCH", "CYBER_SECURITY", "DEV_INFRA", "DEEPTECH_SPACE", "ALL_ACCESS"]:
            report = generate_day_analysis(key)
            self.assertIn("EXTROVERTNERD", report)
            self.assertGreater(len(report), 150)
            self.assertNotIn(FORBIDDEN_KEYWORD, report.lower())

    def test_07_on_demand_month_analysis(self):
        for key in ["STARTUPS_VENTURE", "AI_RESEARCH", "CYBER_SECURITY", "ALL_ACCESS"]:
            report = generate_month_analysis(key)
            self.assertIn("EXTROVERTNERD", report)
            self.assertIn("30-DAY", report)
            self.assertGreater(len(report), 150)
            self.assertNotIn(FORBIDDEN_KEYWORD, report.lower())


if __name__ == "__main__":
    unittest.main()
