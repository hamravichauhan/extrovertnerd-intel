import os
import requests
from typing import List, Dict, Any
from platforms.telegram_pro.config import TELEGRAM_PRO_BOT_TOKEN, get_channel_for_category, NICHE_CATALOG
from security import mask_secret

TELEGRAM_API_BASE = "https://api.telegram.org/bot"


def send_telegram_alert(channel_id: str, text: str) -> bool:
    """Safely dispatches an alert to a private Telegram channel with isolated error handling."""
    if not TELEGRAM_PRO_BOT_TOKEN or not channel_id:
        return False

    url = f"{TELEGRAM_API_BASE}{TELEGRAM_PRO_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": channel_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": False
    }

    try:
        res = requests.post(url, json=payload, timeout=8)
        if res.status_code == 200:
            return True
        else:
            print(f"[-] Telegram dispatch notice ({channel_id}): status {res.status_code}")
            return False
    except Exception as e:
        print(f"[-] Telegram dispatch error for channel {channel_id}: {e}")
        return False


def format_pro_alert(story: Dict[str, Any]) -> str:
    """Formats an executive real-time intelligence card for private Telegram subscribers."""
    cat = story.get("category", "TECH INTELLIGENCE").upper()
    title = story.get("title", "")
    summary = story.get("summary", "")
    source = story.get("source", "Verified Source")
    score = story.get("virality_score", 0)
    why = story.get("why_it_matters", "")
    link = story.get("link", "")

    msg = f"🚨 <b>[{cat} RADAR]</b> &nbsp;⚡ <i>Momentum: {score}/100</i>\n\n"
    msg += f"<b>{title}</b>\n\n"
    if summary:
        msg += f"{summary}\n\n"

    if why:
        msg += f"💡 <b>Strategic Impact:</b>\n{why}\n\n"

    msg += f"🔍 <b>Source:</b> {source}\n"
    if link:
        msg += f"🔗 <a href='{link}'>Direct Paper / Announcement Link</a>\n"

    msg += "\n───────────────\n"
    msg += "🔒 <i>Antigravity Pro Intelligence Feed</i>"
    return msg


def dispatch_high_signal_stories(stories: List[Dict[str, Any]], min_score: int = 65) -> Dict[str, int]:
    """
    Scans analyzed stories and routes high-signal stories to their designated niche channel.
    Operates in isolated sandbox: errors on one channel never affect other channels or the main pipeline.
    """
    stats = {"routed": 0, "skipped_no_channel": 0, "failed": 0}

    for story in stories:
        score = story.get("virality_score", 0)
        if score < min_score:
            continue

        category = story.get("category", "")
        channel_id = get_channel_for_category(category)

        if not channel_id:
            stats["skipped_no_channel"] += 1
            continue

        alert_text = format_pro_alert(story)
        success = send_telegram_alert(channel_id, alert_text)

        if success:
            stats["routed"] += 1
            # Also mirror to ALL_ACCESS VIP channel if configured
            vip_channel = NICHE_CATALOG["ALL_ACCESS"]["channel_id"]
            if vip_channel and vip_channel != channel_id:
                send_telegram_alert(vip_channel, alert_text)
        else:
            stats["failed"] += 1

    return stats


if __name__ == "__main__":
    test_story = {
        "title": "Quantum Error Correction Thresholds Surpassed in Cryogenic Trials",
        "category": "Quantum Tech",
        "summary": "Researchers achieve 99.9% gate fidelity using superconducting qubits.",
        "why_it_matters": "Fundamental leap toward commercially viable fault-tolerant quantum algorithms.",
        "source": "Nature Physics / Lab Wire",
        "virality_score": 92,
        "link": "https://nature.com/articles/sample"
    }
    card = format_pro_alert(test_story)
    print("Sample Pro Alert Card:")
    print(card)
