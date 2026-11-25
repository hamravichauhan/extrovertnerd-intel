import os
import json
import urllib.parse
import requests
from typing import List, Dict, Any, Optional
from platforms.telegram_pro.config import TELEGRAM_PRO_BOT_TOKEN, get_channel_for_category, NICHE_CATALOG
from security import mask_secret

TELEGRAM_API_BASE = "https://api.telegram.org/bot"


def build_channel_post_keyboard(story: Dict[str, Any]) -> Dict[str, Any]:
    """Builds interactive community reaction, discussion, and 1-tap share buttons for channel posts."""
    title = story.get("title", "Tech News")
    link = story.get("link") or story.get("primary_url") or "https://t.me/extrovertNerd_news_bot"
    sid = story.get("id") or str(abs(hash(title)))[:10]
    encoded_share_text = urllib.parse.quote(f"⚡ {title}\n\nVia @extrovertNerd_news_bot")
    share_url = f"https://t.me/share/url?url={urllib.parse.quote(link)}&text={encoded_share_text}"

    buttons = [
        [
            {"text": "🔥 High Signal", "callback_data": f"rx_fire_{sid[:12]}"},
            {"text": "💡 Insightful", "callback_data": f"rx_bulb_{sid[:12]}"},
            {"text": "🚀 Share", "url": share_url}
        ],
        [
            {"text": "🤖 Deep Dive in Bot", "url": f"https://t.me/extrovertNerd_news_bot?start=story_{sid[:12]}"},
            {"text": "🔗 Source Wire", "url": link}
        ]
    ]
    return {"inline_keyboard": buttons}


def send_telegram_alert(
    channel_id: str,
    text: str,
    image_path: Optional[str] = None,
    image_url: Optional[str] = None,
    reply_markup: Optional[Dict[str, Any]] = None
) -> bool:
    """Safely dispatches an alert (with photo and inline buttons if available) to a private Telegram channel."""
    if not TELEGRAM_PRO_BOT_TOKEN or not channel_id:
        return False

    # Try photo dispatch if image is available
    if image_path and os.path.exists(image_path):
        try:
            url = f"{TELEGRAM_API_BASE}{TELEGRAM_PRO_BOT_TOKEN}/sendPhoto"
            caption = text[:1020]
            data_payload = {"chat_id": channel_id, "caption": caption, "parse_mode": "HTML"}
            if reply_markup:
                data_payload["reply_markup"] = json.dumps(reply_markup)

            with open(image_path, "rb") as f:
                res = requests.post(
                    url,
                    data=data_payload,
                    files={"photo": f},
                    timeout=12
                )
            if res.status_code == 200:
                return True
        except Exception as e:
            print(f"[-] Photo dispatch error ({channel_id}): {e}")

    elif image_url and (image_url.startswith("http://") or image_url.startswith("https://")):
        try:
            url = f"{TELEGRAM_API_BASE}{TELEGRAM_PRO_BOT_TOKEN}/sendPhoto"
            caption = text[:1020]
            payload = {"chat_id": channel_id, "photo": image_url, "caption": caption, "parse_mode": "HTML"}
            if reply_markup:
                payload["reply_markup"] = reply_markup

            res = requests.post(url, json=payload, timeout=10)
            if res.status_code == 200:
                return True
        except Exception:
            pass

    # Fallback to standard formatted text message
    url = f"{TELEGRAM_API_BASE}{TELEGRAM_PRO_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": channel_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": False
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup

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


def send_telegram_document(
    channel_id: str,
    document_path: str,
    caption: str = ""
) -> bool:
    """Dispatches an executive PDF dossier or file directly to a Telegram channel."""
    if not TELEGRAM_PRO_BOT_TOKEN or not channel_id or not os.path.exists(document_path):
        return False
    try:
        url = f"{TELEGRAM_API_BASE}{TELEGRAM_PRO_BOT_TOKEN}/sendDocument"
        with open(document_path, "rb") as f:
            res = requests.post(
                url,
                data={"chat_id": channel_id, "caption": caption[:1020], "parse_mode": "HTML"},
                files={"document": f},
                timeout=25
            )
        return res.status_code == 200
    except Exception as e:
        print(f"[-] Telegram document dispatch error ({channel_id}): {e}")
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
    msg += "🔒 <i>ExtrovertNerd Pro Intelligence Feed</i>"
    return msg


def dispatch_high_signal_stories(
    stories: List[Dict[str, Any]],
    min_score: int = 50,
    max_per_channel: int = 4
) -> Dict[str, Any]:
    """
    Scans analyzed stories and routes high-signal stories to their designated niche channel.
    Operates in isolated sandbox: errors on one channel never affect other channels or the main pipeline.
    """
    stats = {"routed": 0, "skipped_no_channel": 0, "failed": 0, "by_channel": {}}

    # Group qualified stories by channel
    channel_buckets: Dict[str, List[Dict[str, Any]]] = {}
    for story in stories:
        score = story.get("virality_score", 0)
        if score < min_score:
            continue

        category = story.get("category", "")
        channel_id = get_channel_for_category(category)
        if not channel_id:
            stats["skipped_no_channel"] += 1
            continue

        channel_buckets.setdefault(channel_id, []).append(story)

    # Sort each bucket by virality score descending and dispatch top stories
    vip_channel = NICHE_CATALOG["ALL_ACCESS"]["channel_id"]

    for ch_id, ch_stories in channel_buckets.items():
        sorted_stories = sorted(ch_stories, key=lambda s: s.get("virality_score", 0), reverse=True)
        top_slice = sorted_stories[:max_per_channel]

        for s in top_slice:
            alert_text = format_pro_alert(s)
            img_path = s.get("image_path")
            img_url = s.get("image_url") or s.get("lead_image_url")
            kb = build_channel_post_keyboard(s)

            success = send_telegram_alert(ch_id, alert_text, image_path=img_path, image_url=img_url, reply_markup=kb)
            if success:
                stats["routed"] += 1
                stats["by_channel"][ch_id] = stats["by_channel"].get(ch_id, 0) + 1

                # Also mirror top 1 per channel to ALL_ACCESS VIP channel
                if vip_channel and vip_channel != ch_id and s == top_slice[0]:
                    send_telegram_alert(vip_channel, alert_text, image_path=img_path, image_url=img_url, reply_markup=kb)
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
