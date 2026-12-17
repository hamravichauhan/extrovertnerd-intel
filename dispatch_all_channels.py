#!/usr/bin/env python3
"""
Live Multi-Channel Telegram Dispatcher
Fetches live harvested and refined intelligence and posts real stories to each of the 6 Telegram channels.
"""

import os
import sys
import time
from typing import Dict, List, Any
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

from collectors import collect_all_sources
from intelligence import cluster_and_enrich_stories
from data_refiner import batch_refine_high_signal_stories
from procedural_visual import ensure_story_visual
from platforms.telegram_pro.config import NICHE_CATALOG, get_channel_for_category
from platforms.telegram_pro.dispatcher import (
    format_pro_alert,
    send_telegram_alert,
    build_channel_post_keyboard,
    send_telegram_document,
    claim_story_dispatch,
    get_stable_story_id,
    release_story_dispatch_claim,
)
from platforms.telegram_pro.tailored_formatters import (
    format_tailored_alert,
    build_tailored_keyboard
)
from platforms.telegram_pro.visual_card import generate_briefing_card
from vault import init_vault, save_stories_to_vault
from report_generator import generate_b2b_executive_report


def run_live_dispatch_to_all_channels(stories_per_channel: int = 3):
    print("=" * 65)
    print(" [EXTROVERTNERD] LAUNCHING LIVE MULTI-CHANNEL TELEGRAM DISPATCH")
    print("=" * 65)

    init_vault()

    # 1. Collect live sources
    print("\n[1/4] Ingesting real-time global tech wires...")
    raw = collect_all_sources("ALL")
    print(f"      Harvested {len(raw)} raw items.")

    # 2. Semantic Clustering & Virality Analysis
    print("\n[2/4] Clustering & Scoring Virality...")
    enriched = cluster_and_enrich_stories(raw)
    refined = batch_refine_high_signal_stories(enriched)
    print(f"      Refined {len(refined)} high-signal stories.")

    # 3. Archive to Vault
    save_stories_to_vault(refined)

    # 4. Partition by target channel
    print("\n[3/4] Partitioning Stories Across 6 Niche Channels...")
    channel_buckets: Dict[str, List[Dict[str, Any]]] = {
        NICHE_CATALOG["AI_RESEARCH"]["channel_id"]: [],
        NICHE_CATALOG["CYBER_SECURITY"]["channel_id"]: [],
        NICHE_CATALOG["DEEPTECH_SPACE"]["channel_id"]: [],
        NICHE_CATALOG["DEV_INFRA"]["channel_id"]: [],
        NICHE_CATALOG["STARTUPS_VENTURE"]["channel_id"]: [],
        NICHE_CATALOG["ALL_ACCESS"]["channel_id"]: []
    }

    for story in refined:
        cat = story.get("category", "")
        ch_id = get_channel_for_category(cat)
        if ch_id in channel_buckets:
            channel_buckets[ch_id].append(story)
        else:
            channel_buckets[NICHE_CATALOG["ALL_ACCESS"]["channel_id"]].append(story)

    # 5. Dispatch top stories with visuals to each channel
    print("\n[4/4] Delivering Formatted Visual Intelligence to Channels...\n")
    stats = {}

    for spec_key, spec in NICHE_CATALOG.items():
        ch_id = spec["channel_id"]
        title = spec["title"]
        candidates = channel_buckets.get(ch_id, [])

        # If a channel has fewer stories, pull top stories matching keywords
        if len(candidates) < stories_per_channel and spec_key != "ALL_ACCESS":
            for s in refined:
                if s not in candidates:
                    s_text = (s.get("title", "") + " " + s.get("summary", "")).lower()
                    if spec_key == "CYBER_SECURITY" and any(k in s_text for k in ["cve", "security", "exploit", "patch", "vulnerability", "hack", "breach"]):
                        candidates.append(s)
                    elif spec_key == "DEEPTECH_SPACE" and any(k in s_text for k in ["space", "nasa", "quantum", "physics", "satellite", "orbit"]):
                        candidates.append(s)
                    elif spec_key == "STARTUPS_VENTURE" and any(k in s_text for k in ["funding", "raise", "valuation", "series", "round", "invest", "venture"]):
                        candidates.append(s)

        # Sort candidates by score
        candidates.sort(key=lambda s: s.get("virality_score", 0), reverse=True)
        top_stories = candidates[:stories_per_channel]

        print(f"[Channel] {title} ({ch_id})")
        print(f"   Candidate pool: {len(candidates)} | Selected: {len(top_stories)}")

        delivered = 0
        for s in top_stories:
            sid = get_stable_story_id(s)
            if not claim_story_dispatch(sid, ch_id, int(s.get("virality_score", 0))):
                continue
            # Ensure visual exists (photo or procedural graphic or tailored visual card)
            ensure_story_visual(s)
            alert_text = format_tailored_alert(s, channel_key=spec_key)
            img_path = s.get("image_path")
            img_url = s.get("image_url") or s.get("lead_image_url")
            if not img_path or not os.path.exists(img_path):
                try:
                    img_path = generate_briefing_card(s, channel_key=spec_key)
                except Exception:
                    pass
            kb = build_tailored_keyboard(s, channel_key=spec_key)

            ok = send_telegram_alert(ch_id, alert_text, image_path=img_path, image_url=img_url, reply_markup=kb)
            if ok:
                delivered += 1
                print(f"   [Posted] {s.get('title')[:55]}...")
            else:
                release_story_dispatch_claim(sid, ch_id)
                print(f"   [-] Failed to post: {s.get('title')[:55]}...")
            time.sleep(1.2)  # Avoid rate limit

        stats[spec_key] = delivered
        print()

    # Also deliver B2B Executive Dossier PDF to VIP Channel
    vip_ch = NICHE_CATALOG["ALL_ACCESS"]["channel_id"]
    if vip_ch:
        print(f"[PDF] Delivering Daily Executive Dossier PDF to VIP Channel ({vip_ch})...")
        try:
            pdf_path = generate_b2b_executive_report()
            caption = (
                "<b>[EXTROVERTNERD VIP EXECUTIVE BRIEFING DOSSIER]</b>\n"
                "───────────────\n"
                "Proprietary deep-dive intelligence report covering verified milestones, "
                "venture funding rounds, and zero-day vulnerabilities across the global technology landscape."
            )
            doc_ok = send_telegram_document(vip_ch, pdf_path, caption=caption)
            if doc_ok:
                print("   [Delivered] Executive PDF Dossier to VIP Channel!")
        except Exception as pdf_err:
            print(f"   [-] PDF dossier delivery notice: {pdf_err}")

    print("=" * 65)
    print(" [COMPLETE] SUMMARY OF POSTS DELIVERED:")
    for k, count in stats.items():
        print(f"   • {NICHE_CATALOG[k]['title']}: {count} stories posted")
    print("=" * 65)
    return stats


if __name__ == "__main__":
    count = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 3
    run_live_dispatch_to_all_channels(stories_per_channel=count)
