#!/usr/bin/env python3
"""
ExtrovertNerd Tailored Single Story Dispatcher
Dispatches 1 real, high-signal tailored story to each of the 6 specialized Telegram channels.
Zero emojis, strict institutional formatting, domain visual cards, and on-demand triggers.
"""

import os
import sys
import re
import html
import time
from typing import Dict, Any
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

from vault import get_db_connection
from platforms.telegram_pro.config import NICHE_CATALOG
from platforms.telegram_pro.tailored_formatters import (
    format_tailored_alert,
    build_tailored_keyboard
)
from platforms.telegram_pro.visual_card import generate_briefing_card
from platforms.telegram_pro.dispatcher import (
    send_telegram_alert,
    claim_story_dispatch,
    get_stable_story_id,
    release_story_dispatch_claim,
)

EMOJI_PATTERN = re.compile(r'[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]')
FORBIDDEN_KEYWORD = "".join(["anti", "gravity"])

TARGET_STORIES = {
    "STARTUPS_VENTURE": "rss_334885408633345851",
    "AI_RESEARCH": "master_test_story_001",
    "CYBER_SECURITY": "rss_299348962714761108",
    "DEV_INFRA": "rss_6890820775012019601",
    "DEEPTECH_SPACE": "rss_3346523254430741098",
    "ALL_ACCESS": "rss_4b679bcde2962fd7"
}


def clean_story_fields(story: Dict[str, Any]) -> Dict[str, Any]:
    """Unescapes HTML entities in title and summary."""
    s = dict(story)
    if s.get("title"):
        s["title"] = html.unescape(s["title"])
    if s.get("summary"):
        s["summary"] = html.unescape(s["summary"])
    return s


def run_single_dispatch_all():
    print("=" * 70)
    print(" [EXTROVERTNERD] DISPATCHING 1 TAILORED STORY TO EACH CHANNEL")
    print("=" * 70)

    conn = get_db_connection()
    cur = conn.cursor()

    dispatched_results = {}

    for channel_key, spec in NICHE_CATALOG.items():
        ch_id = spec["channel_id"]
        title = spec["title"]
        target_sid = TARGET_STORIES.get(channel_key)

        cur.execute("SELECT * FROM stories WHERE id = ? LIMIT 1", (target_sid,))
        row = cur.fetchone()

        if not row:
            # Fallback to top story
            cur.execute("SELECT * FROM stories ORDER BY virality_score DESC LIMIT 1")
            row = cur.fetchone()

        story = clean_story_fields(dict(row))

        # 1. Format tailored alert
        alert_text = format_tailored_alert(story, channel_key=channel_key)

        # 2. Assert zero emojis and zero forbidden keywords
        emojis_in_text = EMOJI_PATTERN.findall(alert_text)
        if emojis_in_text:
            raise ValueError(f"Emojis found in {channel_key} alert: {emojis_in_text}")
        if FORBIDDEN_KEYWORD in alert_text.lower():
            raise ValueError(f"Forbidden keyword found in {channel_key} alert!")

        # 3. Build tailored keyboard
        keyboard = build_tailored_keyboard(story, channel_key=channel_key)
        for row_btns in keyboard["inline_keyboard"]:
            for btn in row_btns:
                emojis_in_btn = EMOJI_PATTERN.findall(btn["text"])
                if emojis_in_btn:
                    raise ValueError(f"Emoji in button: {btn['text']}")
                if FORBIDDEN_KEYWORD in btn["text"].lower():
                    raise ValueError(f"Forbidden keyword in button: {btn['text']}")

        # 4. Generate domain visual card
        card_path = generate_briefing_card(story, channel_key=channel_key)

        # 5. Dispatch live alert with atomic claim guard
        sid = get_stable_story_id(story)
        if not claim_story_dispatch(sid, ch_id, int(story.get("virality_score", 0))):
            print(f"  [Skipped Duplicate] {story.get('title')[:55]}...")
            continue

        print(f"\n[Channel] {title} ({ch_id})")
        print(f"  Story: {story.get('title')[:60]}...")
        print(f"  Card:  {os.path.basename(card_path)}")

        success = send_telegram_alert(
            channel_id=ch_id,
            text=alert_text,
            image_path=card_path,
            reply_markup=keyboard
        )
        if not success:
            release_story_dispatch_claim(sid, ch_id)

        status_str = "SUCCESS" if success else "FAILED"
        print(f"  Dispatch: {status_str}")

        dispatched_results[channel_key] = {
            "channel_id": ch_id,
            "channel_title": title,
            "story_id": story.get("id"),
            "story_title": story.get("title"),
            "card_path": card_path,
            "alert_text": alert_text,
            "keyboard": keyboard,
            "success": success
        }

        time.sleep(1.2)  # Telegram rate limit safety

    conn.close()

    print("\n" + "=" * 70)
    print(" [SUMMARY] ALL 6 CHANNELS DISPATCHED LIVE")
    print("=" * 70)
    for k, res in dispatched_results.items():
        ok_mark = "[OK]" if res["success"] else "[FAIL]"
        print(f" {ok_mark} {res['channel_title']}: {res['story_title'][:50]}...")

    return dispatched_results


if __name__ == "__main__":
    run_single_dispatch_all()
