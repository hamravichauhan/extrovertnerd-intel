#!/usr/bin/env python3
"""
Master End-to-End Infrastructure Verification Test Suite
Executes comprehensive automated testing across all 8 production modules.
"""

import os
import sys
import json
import time
import shutil
import sqlite3
from datetime import datetime, timezone
from fastapi.testclient import TestClient

# 1. Imports
from config import DATA_DIR
import vault
import data_refiner
from procedural_visual import generate_procedural_backdrop, CATEGORY_THEMES
import auth_manager
from api import app
from platforms.telegram_pro.config import NICHE_CATALOG
import bot_service
from platforms.linkedin.dispatcher import dispatch_linkedin_deck_and_post
from platforms.twitter.dispatcher import dispatch_twitter_thread
from platforms.newsletter.dispatcher import dispatch_newsletter_edition
import watchdog
from scheduler import AutonomousScheduler


class TestRunner:
    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.tests_run = 0

    def assert_true(self, condition: bool, description: str):
        self.tests_run += 1
        if condition:
            self.passed += 1
            print(f"  ✅ [PASS] {description}")
        else:
            self.failed += 1
            print(f"  ❌ [FAIL] {description}")

    def summary(self) -> bool:
        print("\n" + "=" * 65)
        print(f" 🏁 MASTER INFRASTRUCTURE TEST SUITE RESULTS")
        print("=" * 65)
        print(f" Total Tests Run:  {self.tests_run}")
        print(f" Tests Passed:     {self.passed}")
        print(f" Tests Failed:     {self.failed}")
        pct = round((self.passed / self.tests_run) * 100, 1) if self.tests_run > 0 else 0
        print(f" Success Rate:     {pct}%")
        print("=" * 65)
        return self.failed == 0


def run_all_tests():
    runner = TestRunner()

    print("\n📦 MODULE 1: VAULT & LOCAL STORAGE ENGINE")
    print("-" * 55)
    vault.init_vault()
    db_path = vault.DB_PATH
    runner.assert_true(os.path.exists(db_path), f"tech_vault.db initialized on disk ({os.path.basename(db_path)})")

    # Test story archival
    test_story = {
        "id": "master_test_story_001",
        "title": "OpenAI Releases GPT-5.5 with Trillion Parameter Reasoning",
        "summary": "OpenAI announced GPT-5.5 reasoning architecture.",
        "category": "AI",
        "link": "https://openai.com/blog/gpt-5-5-preview",
        "source": "OpenAI Blog",
        "tier": "TOP_10",
        "virality_score": 96.5,
        "metrics": ["$10B Compute", "4.2x Faster", "100K context"],
        "key_quotes": ["This represents the largest leap in reasoning since Transformers."],
        "key_people": ["Sam Altman", "Mira Murati"],
        "image_url": "https://images.unsplash.com/photo-test",
        "why_it_matters": "Fundamental shift towards autonomous scientific reasoning."
    }
    save_res = vault.save_stories_to_vault([test_story])
    runner.assert_true(save_res.get("total") == 1, "Story archived via save_stories_to_vault()")
    
    # Verify retrieval
    top_radar = vault.get_stories_by_tier(tier="TOP_10", limit=10)
    found = any(s.get("id") == "master_test_story_001" for s in top_radar)
    runner.assert_true(found, "Archived story retrievable via get_stories_by_tier()")

    # Test subscriber capture
    sub_ok = vault.save_subscriber("founder@deepmind.com", tier="vip")
    runner.assert_true(sub_ok, "Subscriber saved to vault")
    count = vault.get_subscribers_count()
    runner.assert_true(count >= 1, f"Subscriber count valid: {count}")

    # Test story arc
    vault.save_story_arc({
        "arc_id": "arc_openai_reasoning",
        "arc_title": "The Evolution of Frontier Reasoning Models",
        "primary_entity": "OpenAI",
        "event_type": "Model Release",
        "first_seen": datetime.now(timezone.utc).isoformat(),
        "last_updated": datetime.now(timezone.utc).isoformat(),
        "chapter_count": 2,
        "summary_arc": "Tracking updates from o1 to GPT-5.5.",
        "timeline": [{"story_id": "master_test_story_001", "title": "GPT-5.5 launch"}]
    })
    arc = vault.get_story_arc("arc_openai_reasoning")
    runner.assert_true(arc is not None and arc.get("arc_id") == "arc_openai_reasoning", "Story arc tracked in vault")


    print("\n🧠 MODULE 2: DATA REFINER 5-PILLAR ENGINE")
    print("-" * 55)
    raw_text = (
        "You won't believe how Anthropic raised $750M at an $18B valuation to fix CVE-2026-9921! "
        "CEO Dario Amodei said: 'Safety research requires scale and rigorous red-teaming.' "
        "The model is 3.5x faster with 98% accuracy."
    )
    metrics = data_refiner.extract_quantitative_metrics("Anthropic raises $750M at $18B valuation", raw_text)
    runner.assert_true(any("$750M" in m or "$18B" in m for m in metrics), f"Hard metrics extracted: {metrics}")
    quotes = data_refiner.extract_executive_quotes(raw_text)
    runner.assert_true(len(quotes) > 0, f"Key quotes extracted: {quotes}")
    declicked = data_refiner.normalize_clickbait_headline("You won't believe how Anthropic raised $750M")
    runner.assert_true("You won't believe" not in declicked, f"Clickbait cleaned: '{declicked}'")


    print("\n🎨 MODULE 3: 4-TIER PROCEDURAL VISUAL ENGINE")
    print("-" * 55)
    visual_path = generate_procedural_backdrop(
        category="DEV_SECURITY",
        title="Zero-Day Kernel Exploit Mitigated in Linux 6.12",
        story_id="master_test_cve",
        metrics=["CVE-2026-4401", "CVSS 9.8 Critical"]
    )
    runner.assert_true(os.path.exists(visual_path), f"Procedural asset generated: {os.path.basename(visual_path)}")
    runner.assert_true(os.path.getsize(visual_path) > 50000, "Asset size exceeds 50KB (high resolution)")
    if os.path.exists(visual_path):
        os.remove(visual_path)


    print("\n🌐 MODULE 4: ENTERPRISE REST API & MONETIZATION")
    print("-" * 55)
    client = TestClient(app)

    # Health & OpenAPI/MCP tool endpoints
    r_health = client.get("/health")
    runner.assert_true(r_health.status_code == 200, "GET /health returns 200 OK")
    
    r_mcp = client.get("/mcp/tools")
    runner.assert_true(r_mcp.status_code == 200 and "tools" in r_mcp.json(), "GET /mcp/tools returns AI agent schema")

    # Auth & Tier rate limiting
    headers_free = {"X-API-Key": "agy_free_dev_001"}
    r_top = client.get("/api/v1/stories/top?limit=5", headers=headers_free)
    runner.assert_true(r_top.status_code == 200, "Authenticated GET /stories/top returns 200")
    runner.assert_true("X-RateLimit-Limit" in r_top.headers, "RateLimit headers present in response")

    # Arcs & Radar
    r_arcs = client.get("/api/v1/arcs", headers=headers_free)
    runner.assert_true(r_arcs.status_code == 200, "GET /api/v1/arcs returns 200")

    # Newsletter subscription API
    r_sub = client.post("/api/v1/newsletter/subscribe", json={"email": "cto@techcorp.io", "tier": "pro"})
    runner.assert_true(r_sub.status_code == 200 and r_sub.json().get("status") == "subscribed", "POST /api/v1/newsletter/subscribe succeeds")


    print("\n🤖 MODULE 5: TELEGRAM 6-CHANNEL INFRASTRUCTURE")
    print("-" * 55)
    runner.assert_true(len(NICHE_CATALOG) >= 6, f"Niche Catalog contains {len(NICHE_CATALOG)} channels")
    for key, spec in NICHE_CATALOG.items():
        runner.assert_true(bool(spec.get("title")), f"Catalog entry [{key}] has title")
        runner.assert_true(bool(spec.get("channel_id")), f"Catalog entry [{key}] has channel_id ({spec.get('channel_id')})")

    # Test keyboard menu structures
    main_kb = bot_service.build_main_menu()
    runner.assert_true("inline_keyboard" in main_kb, "Interactive main menu keyboard generated")
    chan_kb = bot_service.build_channels_menu()
    runner.assert_true(len(chan_kb.get("inline_keyboard", [])) >= 6, "All 6 channels rendered on keyboard")


    print("\n📣 MODULE 6: MULTI-PLATFORM SOCIAL DISPATCHERS")
    print("-" * 55)
    test_dir = os.path.join(DATA_DIR, "test_dispatch")
    os.makedirs(test_dir, exist_ok=True)
    dummy_pdf = os.path.join(test_dir, "test_doc.pdf")
    with open(dummy_pdf, "wb") as f:
        f.write(b"%PDF-1.4 test document content")

    # LinkedIn
    li_res = dispatch_linkedin_deck_and_post(dummy_pdf, "Test LinkedIn intelligence post", test_dir)
    runner.assert_true(li_res["status"] in ["SUCCESS", "ready_offline", "SANDBOX_SAVED"], f"LinkedIn Dispatch: {li_res['status']}")

    # Twitter
    tw_res = dispatch_twitter_thread(["1/3 Breaking AI discovery", "2/3 Benchmark metrics", "3/3 Full dossier"], test_dir)
    runner.assert_true(tw_res["status"] in ["SUCCESS", "ready_offline", "SANDBOX_SAVED"], f"Twitter Dispatch: {tw_res['status']}")

    # Newsletter
    nl_res = dispatch_newsletter_edition("The Daily Byte - Edition 1", "<h1>Headline</h1><p>Body</p>", test_dir)
    runner.assert_true(nl_res["status"] in ["SUCCESS", "ready_offline", "SANDBOX_SAVED"], f"Newsletter Dispatch: {nl_res['status']}")
    
    try:
        shutil.rmtree(test_dir)
    except Exception:
        pass


    print("\n💻 MODULE 7: PUBLIC WEB DASHBOARD & PREVIEW")
    print("-" * 55)
    r_web = client.get("/")
    runner.assert_true(r_web.status_code == 200, "GET / renders HTML dashboard")
    runner.assert_true("Developing Story Arcs" in r_web.text, "Web dashboard contains Developing Story Arcs explorer")
    runner.assert_true("radar" in r_web.text.lower(), "Web dashboard contains radar branding")
    runner.assert_true("filterCards" in r_web.text, "Web dashboard contains real-time search & filter script")
    runner.assert_true("/api/v1/newsletter/subscribe" in r_web.text, "Web dashboard contains newsletter submission endpoint")


    print("\n⏱️ MODULE 8: 24/7 SCHEDULER & WATCHDOG ENGINE")
    print("-" * 55)
    # Test watchdog diagnostics
    diag = watchdog.run_full_diagnostics(silent=True)
    runner.assert_true(diag["status"] in ["HEALTHY", "DEGRADED"], f"Watchdog reports status: {diag['status']}")
    runner.assert_true(diag["components"]["visual_engine"]["status"] == "HEALTHY", "Visual engine healthy")
    runner.assert_true(diag["components"]["telegram"]["status"] == "HEALTHY", "Telegram Bot API healthy")

    # Test scheduler logic
    scheduler = AutonomousScheduler(schedule_times=["02:00", "08:00", "14:00", "20:00"], use_utc=True)
    next_run = scheduler.calculate_next_run()
    runner.assert_true(next_run > datetime.now(timezone.utc), f"Scheduler next run properly computed: {next_run}")

    return runner.summary()


if __name__ == "__main__":
    success = run_all_tests()
    sys.exit(0 if success else 1)
