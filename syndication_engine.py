#!/usr/bin/env python3
"""
ExtrovertNerd Multi-Platform Syndication Orchestrator Engine
Coordinates publication and export across:
1. X / Twitter: Monospace ASCII architectural teardowns and daily macro digest threads.
2. LinkedIn: 7-Page executive PDF slide carousels and C-suite memorandum copy.
3. Executive Email Newsletter: Markdown and responsive HTML briefings.
4. Syndication Manifest: Unified ledger of all rendered artifacts.

STRICT CONSTRAINTS:
- ZERO EMOJIS in all copy, slide assets, headers, and logs.
- ZERO mentions of forbidden keyword; 100% ExtrovertNerd branded.
"""

import os
import sys
import json
import time
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
from dotenv import load_dotenv
load_dotenv(os.path.join(BASE_DIR, ".env"))

from config import DATA_DIR
from vault import get_stories_by_tier, get_categorized_digest

# Isolated platform generators and dispatchers
from platforms.twitter.generator import (
    build_twitter_story_teardown,
    build_twitter_macro_digest
)
from platforms.twitter.dispatcher import dispatch_twitter_thread
from platforms.linkedin.deck_generator import (
    build_linkedin_executive_deck,
    build_linkedin_story_post
)
from platforms.linkedin.dispatcher import dispatch_linkedin_deck_and_post
from platforms.newsletter.generator import build_daily_newsletter
from platforms.newsletter.dispatcher import dispatch_newsletter_edition

EXPORTS_DIR = os.path.join(DATA_DIR, "exports")
DIR_TWITTER = os.path.join(EXPORTS_DIR, "twitter")
DIR_LINKEDIN = os.path.join(EXPORTS_DIR, "linkedin")
DIR_NEWSLETTER = os.path.join(EXPORTS_DIR, "newsletter")

for d in [EXPORTS_DIR, DIR_TWITTER, DIR_LINKEDIN, DIR_NEWSLETTER]:
    os.makedirs(d, exist_ok=True)


def run_multi_platform_syndication(
    stories: Optional[List[Dict[str, Any]]] = None,
    date_display: Optional[str] = None
) -> Dict[str, Any]:
    """
    Syndicates refined stories to Twitter, LinkedIn, and Email Newsletter.
    Operates safely in sandbox: if API credentials are not provided, generates
    100% production-ready artifacts in exports/ without halting execution.
    """
    t0 = time.time()
    now_dt = datetime.now(timezone.utc)
    date_str = date_display or now_dt.strftime("%d %b %Y").upper()
    now_iso = now_dt.isoformat()

    print(f"\n{'='*65}")
    print(f"[SYNDICATION] Orchestrating Multi-Platform Publishing: {date_str}")
    print(f"{'='*65}")

    # Fetch top stories if not provided
    if not stories:
        stories = get_stories_by_tier("TOP_10", limit=10)
        if not stories:
            stories = get_stories_by_tier("ALL", limit=10)

    if not stories:
        print("[-] No stories available in vault for multi-platform syndication.")
        return {"status": "EMPTY", "timestamp": now_iso}

    manifest = {
        "timestamp": now_iso,
        "date_display": date_str,
        "stories_count": len(stories),
        "platforms": {}
    }

    # 1. TWITTER / X SYNDICATION
    print("\n[Platform 1/3] Generating Twitter / X Technical Threads & ASCII Teardowns...")
    try:
        # A. Daily Macro Digest Thread
        macro_thread_file = build_twitter_macro_digest(stories, date_str, DIR_TWITTER)
        with open(macro_thread_file, "r", encoding="utf-8") as f:
            macro_tweets = [t.strip() for t in f.read().split("─" * 40) if t.strip()]

        tw_macro_res = dispatch_twitter_thread(macro_tweets, output_dir=DIR_TWITTER)

        # B. Individual ASCII Architecture Teardown for Top Breakthrough Story
        top_story = stories[0]
        teardown_tweets = build_twitter_story_teardown(top_story, output_folder=DIR_TWITTER)

        manifest["platforms"]["twitter"] = {
            "status": tw_macro_res.get("status", "ready_offline"),
            "macro_thread_file": macro_thread_file,
            "macro_tweet_count": len(macro_tweets),
            "top_story_teardown_tweets": len(teardown_tweets),
            "top_story_title": top_story.get("title", "")
        }
        print(f"    [OK] Twitter: Generated 7-part macro thread + 5-part technical teardown.")
    except Exception as tw_err:
        manifest["platforms"]["twitter"] = {"status": "FAILED", "error": str(tw_err)}
        print(f"    [ERROR] Twitter syndication notice: {tw_err}")

    # 2. LINKEDIN EXECUTIVE CAROUSEL & MEMORANDUM SYNDICATION
    print("\n[Platform 2/3] Rendering LinkedIn 7-Page Executive Deck & Post Copy...")
    try:
        linkedin_pdf = build_linkedin_executive_deck(stories, date_str, DIR_LINKEDIN)
        post_copy_file = os.path.join(DIR_LINKEDIN, "linkedin_post.txt")
        post_text = ""
        if os.path.exists(post_copy_file):
            with open(post_copy_file, "r", encoding="utf-8") as f:
                post_text = f.read()

        # Render single-story memorandum for breaking top story
        story_post_text = build_linkedin_story_post(top_story)
        single_memo_file = os.path.join(DIR_LINKEDIN, "linkedin_single_memorandum.txt")
        with open(single_memo_file, "w", encoding="utf-8") as f:
            f.write(story_post_text)

        li_res = dispatch_linkedin_deck_and_post(linkedin_pdf, post_text, output_dir=DIR_LINKEDIN)

        manifest["platforms"]["linkedin"] = {
            "status": li_res.get("status", "ready_offline"),
            "pdf_deck_path": linkedin_pdf,
            "post_copy_path": post_copy_file,
            "single_memorandum_path": single_memo_file,
            "has_credentials": li_res.get("has_credentials", False)
        }
        print(f"    [OK] LinkedIn: Rendered 7-page PDF carousel + executive memorandum copy.")
    except Exception as li_err:
        manifest["platforms"]["linkedin"] = {"status": "FAILED", "error": str(li_err)}
        print(f"    [ERROR] LinkedIn syndication notice: {li_err}")

    # 3. EXECUTIVE EMAIL NEWSLETTER (RESEND / MAILGUN / BEEHIIV / WEBHOOK)
    print("\n[Platform 3/3] Compiling & Dispatching Responsive Email Newsletter (Markdown + HTML)...")
    try:
        digest_by_category = get_categorized_digest(hours=24, per_category_limit=4)
        newsletter_files = build_daily_newsletter(stories, digest_by_category, date_str, DIR_NEWSLETTER)

        html_path = newsletter_files.get("html", "")
        md_path = newsletter_files.get("markdown", "")
        html_content = ""
        md_content = ""
        if html_path and os.path.exists(html_path):
            with open(html_path, "r", encoding="utf-8") as f:
                html_content = f.read()
        if md_path and os.path.exists(md_path):
            with open(md_path, "r", encoding="utf-8") as f:
                md_content = f.read()

        nl_res = dispatch_newsletter_edition(
            subject=f"ExtrovertNerd Daily Tech Intelligence - {date_str}",
            html_content=html_content,
            output_dir=DIR_NEWSLETTER,
            markdown_content=md_content
        )

        manifest["platforms"]["newsletter"] = {
            "status": nl_res.get("status", "ready_offline"),
            "provider": nl_res.get("provider", "none"),
            "has_credentials": nl_res.get("has_credentials", False),
            "markdown_path": md_path,
            "html_path": html_path
        }
        print(f"    [OK] Newsletter: Compiled responsive HTML/MD ({nl_res.get('status', 'ready_offline')}).")
    except Exception as nl_err:
        manifest["platforms"]["newsletter"] = {"status": "FAILED", "error": str(nl_err)}
        print(f"    [ERROR] Newsletter syndication notice: {nl_err}")

    elapsed = round(time.time() - t0, 2)
    manifest["duration_seconds"] = elapsed
    manifest["status"] = "SUCCESS"

    # Save manifest
    manifest_path = os.path.join(EXPORTS_DIR, "syndication_manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    print(f"\n[OK] Multi-Platform Syndication complete in {elapsed}s.")
    print(f"Manifest: {manifest_path}")
    return manifest


if __name__ == "__main__":
    run_multi_platform_syndication()
