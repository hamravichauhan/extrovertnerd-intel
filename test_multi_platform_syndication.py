"""
Comprehensive Multi-Platform Syndication Verification Suite
Tests:
1. Twitter/X 5-part technical architecture teardown (ASCII blueprint, metrics, CTA).
2. Twitter/X 7-part daily macro intelligence digest (character limits, hook, sectors).
3. LinkedIn 7-page executive deck PDF compilation and post copy.
4. LinkedIn single-story executive memorandum copy.
5. Executive Email Newsletter Markdown and HTML output.
6. Unified Syndication Manifest generation.
7. Strict ZERO EMOJIS verification across all platforms.
8. Strict ZERO FORBIDDEN KEYWORD verification.
"""

import os
import re
import json
import time
import unittest

from platforms.twitter.generator import (
    build_twitter_story_teardown,
    build_twitter_macro_digest
)
from platforms.linkedin.deck_generator import (
    build_linkedin_executive_deck,
    build_linkedin_story_post
)
from platforms.newsletter.generator import build_daily_newsletter
from syndication_engine import (
    run_multi_platform_syndication,
    DIR_TWITTER,
    DIR_LINKEDIN,
    DIR_NEWSLETTER,
    EXPORTS_DIR
)

EMOJI_PATTERN = re.compile(r'[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]')
FORBIDDEN_KEYWORD = "".join(["anti", "gravity"])


class TestMultiPlatformSyndication(unittest.TestCase):

    def setUp(self):
        self.sample_story = {
            "id": "synd_test_001",
            "title": "NVIDIA Blackwell B200 NVLink Cluster Scales to 576 GPUs at Sub-25ms Latency",
            "category": "AI & Foundation Models",
            "summary": "Hyperscale distributed architecture unifies 576 GPUs into a single coherent memory fabric.",
            "why_it_matters": "Eliminates network communication bottlenecks during multi-trillion parameter MoE inference.",
            "virality_score": 97,
            "source": "SemiAnalysis / Hardware Wire",
            "link": "https://semianalysis.com/blackwell-nvlink",
            "metrics": ["576 GPUs", "sub-25ms", "1.8TB/s interconnect", "$3.5M per rack"],
            "key_quotes": ["Blackwell NVLink fabric removes the memory wall for real-time reasoning models."],
            "executive_impact": {
                "developer_engineer": "Requires CUDA 12.8 NCCL collective updates to leverage full 1.8TB/s bidirectional bandwidth.",
                "investor_market": "Solidifies NVIDIA 85% gross margins across tier-1 hyperscaler datacenter capex."
            }
        }

        self.sample_stories = [
            self.sample_story,
            {
                "id": "synd_test_002",
                "title": "Critical OpenSSH Authentication Bypass Exploit Disclosed (CVE-2026-1194)",
                "category": "Cybersecurity & Zero-Days",
                "summary": "Remote code execution flaw in default configurations bypasses PAM authentication.",
                "why_it_matters": "Exposes millions of enterprise Linux nodes to unauthenticated root compromise.",
                "virality_score": 99,
                "source": "Qualys Threat Research",
                "link": "https://qualys.com/advisory",
                "metrics": ["CVSS 9.8", "Port 22", "6.2M hosts"]
            },
            {
                "id": "synd_test_003",
                "title": "SpaceX Starship Completes Propellant Transfer Trial in Orbit",
                "category": "SpaceTech & DeepTech",
                "summary": "Cryogenic methane transfer successful between two orbital vehicles.",
                "why_it_matters": "Unlocks lunar return missions and interplanetary transport architecture.",
                "virality_score": 94,
                "source": "SpaceNews Wire",
                "link": "https://spacenews.com/transfer",
                "metrics": ["150 tons", "185 km orbit", "-160C cryogenic"]
            },
            {
                "id": "synd_test_004",
                "title": "Cloudflare Migrates 45% of Edge Compute to Custom ARM Silicon",
                "category": "Dev & Cloud Infrastructure",
                "summary": "Neoverse-based server fleet cuts watt-per-request power draw by 42%.",
                "why_it_matters": "Lowers operational latency while curbing edge power consumption.",
                "virality_score": 88,
                "source": "Cloudflare Engineering",
                "link": "https://blog.cloudflare.com/arm",
                "metrics": ["42% power reduction", "128 cores", "3.2GHz"]
            },
            {
                "id": "synd_test_005",
                "title": "Physical Intelligence Raises $400M Series A for General-Purpose Robotics",
                "category": "Startups & Venture Capital",
                "summary": "Foundational robot control models trained on multi-embodiment sensor data.",
                "why_it_matters": "Brings LLM-style pretraining to physical actuation and industrial automation.",
                "virality_score": 93,
                "source": "TechCrunch Venture",
                "link": "https://techcrunch.com/pi",
                "metrics": ["$400M", "$2.4B valuation", "Series A"]
            }
        ]

    def test_01_twitter_story_teardown(self):
        """Verify 5-part technical teardown thread with ASCII blueprint."""
        tweets = build_twitter_story_teardown(self.sample_story, output_folder=DIR_TWITTER)
        self.assertEqual(len(tweets), 5, "Teardown thread must have exactly 5 tweets")

        # Tweet 1: Hook + Metrics
        self.assertIn("[TECHNICAL TEARDOWN:", tweets[0])
        self.assertIn("NVIDIA Blackwell", tweets[0])
        self.assertIn("576 GPUs", tweets[0])

        # Tweet 2: Monospace ASCII Blueprint
        self.assertIn("[SYSTEM BLUEPRINT]", tweets[1])
        self.assertIn("[Thread: 2/5]", tweets[1])

        # Tweet 3: Engineering Impact
        self.assertIn("[ENGINEERING IMPACT]", tweets[2])

        # Tweet 4: Market Dynamics
        self.assertIn("[MARKET & COMPETITIVE DYNAMICS]", tweets[3])

        # Tweet 5: CTA & Terminal link
        self.assertIn("[RESEARCH WIRE & FULL DOSSIER]", tweets[4])
        self.assertIn("https://t.me/extrovertNerd_news_bot", tweets[4])

        # Verify Twitter character limits on all tweets
        for idx, tw in enumerate(tweets, start=1):
            self.assertLessEqual(len(tw), 280, f"Tweet {idx} length ({len(tw)}) exceeds Twitter limit 280")
            self.assertEqual(EMOJI_PATTERN.findall(tw), [], f"Emoji found in Tweet {idx}")
            self.assertNotIn(FORBIDDEN_KEYWORD, tw.lower())

    def test_02_twitter_macro_digest(self):
        """Verify 7-part daily macro intelligence digest thread."""
        thread_file = build_twitter_macro_digest(self.sample_stories, "26 NOV 2026", DIR_TWITTER)
        self.assertTrue(os.path.exists(thread_file))

        with open(thread_file, "r", encoding="utf-8") as f:
            content = f.read()

        tweets = [t.strip() for t in content.split("─" * 40) if t.strip()]
        self.assertEqual(len(tweets), 7, "Macro thread must contain exactly 7 tweets")

        self.assertIn("[EXECUTIVE TECH BRIEFING: 5 KEY SHIFTS", tweets[0])
        self.assertIn("[EXTROVERTNERD TERMINAL ACCESS]", tweets[6])

        for idx, tw in enumerate(tweets, start=1):
            self.assertLessEqual(len(tw), 280, f"Macro tweet {idx} exceeds 280 chars: {len(tw)}")
            self.assertEqual(EMOJI_PATTERN.findall(tw), [], f"Emoji in macro tweet {idx}")
            self.assertNotIn(FORBIDDEN_KEYWORD, tw.lower())

    def test_03_linkedin_executive_deck_and_memorandums(self):
        """Verify 7-page PDF carousel and clean executive post copy."""
        pdf_path = build_linkedin_executive_deck(self.sample_stories, "26 NOV 2026", DIR_LINKEDIN)
        self.assertTrue(os.path.exists(pdf_path))
        self.assertGreater(os.path.getsize(pdf_path), 50000, "7-page PDF deck must exceed 50KB")

        post_copy_file = os.path.join(DIR_LINKEDIN, "linkedin_post.txt")
        self.assertTrue(os.path.exists(post_copy_file))
        with open(post_copy_file, "r", encoding="utf-8") as f:
            post_copy = f.read()

        self.assertIn("[EXECUTIVE TECH RADAR", post_copy)
        self.assertIn("NVIDIA Blackwell", post_copy)
        self.assertEqual(EMOJI_PATTERN.findall(post_copy), [], "LinkedIn post copy must have zero emojis")
        self.assertNotIn(FORBIDDEN_KEYWORD, post_copy.lower())

        # Single story executive memorandum
        single_memo = build_linkedin_story_post(self.sample_story)
        self.assertIn("[EXECUTIVE BRIEFING:", single_memo)
        self.assertEqual(EMOJI_PATTERN.findall(single_memo), [])
        self.assertNotIn(FORBIDDEN_KEYWORD, single_memo.lower())

    def test_04_executive_newsletter_sanitization(self):
        """Verify daily newsletter generates zero-emoji Markdown and HTML."""
        digest = {
            "AI & Innovation": [self.sample_story],
            "Cybersecurity": [self.sample_stories[1]]
        }
        res = build_daily_newsletter(self.sample_stories, digest, "26 NOV 2026", DIR_NEWSLETTER)
        self.assertTrue(os.path.exists(res["markdown"]))
        self.assertTrue(os.path.exists(res["html"]))

        with open(res["markdown"], "r", encoding="utf-8") as f:
            md = f.read()
        self.assertEqual(EMOJI_PATTERN.findall(md), [], "Newsletter Markdown must contain zero emojis")
        self.assertNotIn(FORBIDDEN_KEYWORD, md.lower())

    def test_05_orchestrated_multi_platform_syndication(self):
        """Verify full run_multi_platform_syndication orchestrator."""
        manifest = run_multi_platform_syndication(self.sample_stories, "26 NOV 2026")
        self.assertEqual(manifest["status"], "SUCCESS")
        self.assertIn("twitter", manifest["platforms"])
        self.assertIn("linkedin", manifest["platforms"])
        self.assertIn("newsletter", manifest["platforms"])

        manifest_file = os.path.join(EXPORTS_DIR, "syndication_manifest.json")
        self.assertTrue(os.path.exists(manifest_file))


if __name__ == "__main__":
    unittest.main()
