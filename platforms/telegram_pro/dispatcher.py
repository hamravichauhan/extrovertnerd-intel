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
    covered_by = story.get("covered_by", story.get("source", "Verified Source"))
    score = story.get("virality_score", 0)
    why = story.get("why_it_matters", "")
    link = story.get("link", "")
    urgency = story.get("urgency", "STANDARD")
    event_type = story.get("event_type", "ANALYSIS")
    tags = story.get("tech_tags", [])
    key_devs = story.get("key_developments", [])
    exec_impact = story.get("executive_impact", {})

    urgency_badge = "🚨 <b>[CRITICAL ALERT]</b>" if urgency == "CRITICAL" else f"⚡ <b>[{cat} RADAR]</b>"

    msg = f"{urgency_badge} &nbsp;<i>Signal: {score}/100 | {event_type}</i>\n\n"
    msg += f"<b>{title}</b>\n\n"

    # Fused Multi-Source Developments
    if key_devs:
        msg += "📑 <b>Key Developments:</b>\n"
        for d in key_devs[:3]:
            msg += f"• {d}\n"
        msg += "\n"
    elif summary:
        msg += f"{summary}\n\n"

    # Quantitative Metrics & Hard Numbers
    # Safely handle serialized fields
    metrics = story.get("metrics")
    if isinstance(metrics, str):
        try:
            import json
            metrics = json.loads(metrics)
        except Exception:
            metrics = [metrics]
    if metrics:
        msg += f"📊 <b>Key Metrics:</b> {', '.join(metrics)}\n"

    # Direct Executive Quotes
    quotes = story.get("key_quotes")
    if isinstance(quotes, str):
        try:
            import json
            quotes = json.loads(quotes)
        except Exception:
            quotes = [quotes]
    if quotes:
        msg += f"💬 <i>\"{quotes[0]}\"</i>\n\n"

    # 3-Way Executive Impact if available
    exec_impact = story.get("executive_impact")
    if isinstance(exec_impact, str):
        try:
            import json
            exec_impact = json.loads(exec_impact)
        except Exception:
            exec_impact = None

    if isinstance(exec_impact, dict) and exec_impact.get("developer_engineer"):
        msg += f"🛠️ <b>Engineering:</b> {exec_impact['developer_engineer']}\n"
        msg += f"💼 <b>Investor:</b> {exec_impact.get('business_investor', why)}\n\n"
    elif why:
        msg += f"💡 <b>Strategic Impact:</b>\n{why}\n\n"

    # Chronological Story Arc if part of an ongoing narrative
    arc_timeline = story.get("arc_timeline")
    if isinstance(arc_timeline, str):
        try:
            import json
            arc_timeline = json.loads(arc_timeline)
        except Exception:
            arc_timeline = []
    if arc_timeline and len(arc_timeline) > 1:
        chapter = story.get("arc_chapter", len(arc_timeline))
        msg += f"⏳ <b>Story Arc:</b> Chapter {chapter} of {len(arc_timeline)}\n"
        for ch in arc_timeline[:-1]:
            if isinstance(ch, dict):
                msg += f"   └ <i>{ch.get('date', 'Prior')}: {ch.get('title', '')[:55]}...</i>\n"
        msg += "\n"

    if tags:
        tag_line = " ".join([f"#{t.replace(' ', '').replace('&', '')}" for t in tags[:3]])
        msg += f"🏷️ {tag_line}\n"

    msg += f"📢 <b>Covered by:</b> {covered_by}\n"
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
