import os
import time
import html
import json
import urllib.parse
import requests
from typing import List, Dict, Any, Optional
from vault import get_db_connection
from platforms.telegram_pro.config import TELEGRAM_PRO_BOT_TOKEN, get_channel_for_category, NICHE_CATALOG
from platforms.telegram_pro.visual_card import generate_briefing_card
from platforms.telegram_pro.share_sheet import build_share_payloads
from platforms.telegram_pro.tailored_formatters import (
    format_tailored_alert,
    build_tailored_keyboard,
    CHANNEL_PROFILES
)
from security import mask_secret

TELEGRAM_API_BASE = "https://api.telegram.org/bot"


def init_dispatch_db():
    """Initializes channel dispatches ledger to prevent duplicate posts across cycles."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
    CREATE TABLE IF NOT EXISTS channel_dispatches (
        story_id TEXT,
        channel_id TEXT,
        dispatched_at TEXT,
        virality_score INTEGER,
        PRIMARY KEY (story_id, channel_id)
    );
    """)
    conn.commit()
    conn.close()


init_dispatch_db()


def is_story_dispatched(story_id: str, channel_id: str) -> bool:
    """Verifies whether a story was already routed to a specific channel."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM channel_dispatches WHERE story_id = ? AND channel_id = ?", (story_id, channel_id))
    row = cur.fetchone()
    conn.close()
    return bool(row)


def record_story_dispatch(story_id: str, channel_id: str, score: int = 0):
    """Logs successful dispatch into persistent tech vault ledger."""
    conn = get_db_connection()
    cur = conn.cursor()
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")
    cur.execute("""
        INSERT OR REPLACE INTO channel_dispatches (story_id, channel_id, dispatched_at, virality_score)
        VALUES (?, ?, ?, ?)
    """, (story_id, channel_id, now_str, score))
    conn.commit()
    conn.close()


def get_niche_key_for_channel_id(ch_id: str) -> str:
    """Finds catalog key matching channel_id with fallback to ALL_ACCESS."""
    for key, spec in NICHE_CATALOG.items():
        if str(spec.get("channel_id")) == str(ch_id):
            return key
    return "ALL_ACCESS"


def build_channel_post_keyboard(story: Dict[str, Any]) -> Dict[str, Any]:
    """Builds minimal 1-row inline buttons: Ask AI, Read on Web, and PDF Dossier."""
    title = story.get("title", "Tech News")
    full_sid = str(story.get("id") or str(abs(hash(title))))
    sid = full_sid[:12]
    portal_base = (os.getenv("PUBLIC_PORTAL_URL") or "https://ravi486chauhan-new-gen-data.hf.space").strip().rstrip("/")
    story_url = f"{portal_base}/story/{full_sid}" if story.get("id") else portal_base

    return {
        "inline_keyboard": [[
            {"text": "[Ask AI]", "url": f"https://t.me/extrovertNerd_news_bot?start=ask_{sid}"},
            {"text": "[Read on Web]", "url": story_url},
            {"text": "[PDF]", "url": f"https://t.me/extrovertNerd_news_bot?start=pdf_{sid}"},
        ]]
    }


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

    # If photo exists and text fits cleanly within 1000 chars, send as photo caption
    if image_path and os.path.exists(image_path) and len(text) <= 1000:
        try:
            url = f"{TELEGRAM_API_BASE}{TELEGRAM_PRO_BOT_TOKEN}/sendPhoto"
            data_payload = {"chat_id": channel_id, "caption": text, "parse_mode": "HTML"}
            if reply_markup:
                data_payload["reply_markup"] = json.dumps(reply_markup)

            with open(image_path, "rb") as f:
                res = requests.post(url, data=data_payload, files={"photo": f}, timeout=12)
            if res.status_code == 200:
                return True
        except Exception as e:
            print(f"[-] Photo caption dispatch error ({channel_id}): {e}")

    # If text is rich (>1000 chars with ASCII blueprint), send visual card first
    if image_path and os.path.exists(image_path) and len(text) > 1000:
        try:
            url = f"{TELEGRAM_API_BASE}{TELEGRAM_PRO_BOT_TOKEN}/sendPhoto"
            with open(image_path, "rb") as f:
                requests.post(url, data={"chat_id": channel_id}, files={"photo": f}, timeout=10)
        except Exception:
            pass

    # Send full rich message via sendMessage (supports up to 4096 chars)
    url = f"{TELEGRAM_API_BASE}{TELEGRAM_PRO_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": channel_id,
        "text": text[:4000],
        "parse_mode": "HTML",
        "disable_web_page_preview": False
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup

    try:
        res = requests.post(url, json=payload, timeout=10)
        if res.status_code == 200:
            return True
        else:
            print(f"[-] Telegram dispatch notice ({channel_id}): status {res.status_code} ({res.text})")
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
    """Formats a crisp, mobile-first Axios/Bloomberg intelligence card for Telegram subscribers."""
    cat = (story.get("category") or "TECH").upper()
    title = (story.get("title") or "").strip()
    summary = (story.get("summary") or "").strip()
    covered_by = story.get("covered_by", story.get("source", "Verified Wire"))
    score = story.get("virality_score", 0)
    why = (story.get("why_it_matters") or "").strip()
    link = (story.get("link") or "").strip()
    urgency = story.get("urgency", "STANDARD")
    key_devs = story.get("key_developments", [])
    exec_impact = story.get("executive_impact", {})

    badge = "<b>CRITICAL</b>" if urgency == "CRITICAL" else f"<b>{html.escape(cat)}</b>"
    msg = f"{badge} · <code>Signal {score}/100</code>\n"
    msg += f"<b>{html.escape(title)}</b>\n\n"

    # 1. What happened (concise bullets or 2-sentence summary)
    if key_devs and isinstance(key_devs, list):
        msg += "\n".join(f"• {html.escape(str(d))}" for d in key_devs[:2]) + "\n"
    elif summary:
        msg += f"{html.escape(summary[:280])}\n"

    # 2. Inline extracted hard metrics
    metrics = story.get("metrics")
    if isinstance(metrics, str):
        try:
            metrics = json.loads(metrics)
        except Exception:
            metrics = [metrics]
    if metrics:
        clean_m = [f"<code>{html.escape(str(m))}</code>" for m in metrics[:3]]
        msg += f"<b>Numbers:</b> {' · '.join(clean_m)}\n"

    # 3. Highlighted AI Takeaway (prioritize ZeroGPU why_it_matters over static template)
    if isinstance(exec_impact, str):
        try:
            exec_impact = json.loads(exec_impact)
        except Exception:
            exec_impact = None

    takeaway = why or (exec_impact.get("developer_engineer") if isinstance(exec_impact, dict) else "")
    if takeaway:
        msg += f"\n<blockquote><b>Why it matters:</b> {html.escape(str(takeaway)[:360])}</blockquote>\n"

    # 4. Compact Story Arc line (only if multi-chapter)
    arc_timeline = story.get("arc_timeline")
    if isinstance(arc_timeline, str):
        try:
            arc_timeline = json.loads(arc_timeline)
        except Exception:
            arc_timeline = []
    if arc_timeline and len(arc_timeline) > 1:
        chapter = story.get("arc_chapter", len(arc_timeline))
        msg += f"\n<i>Saga: Chapter {chapter} of {len(arc_timeline)}</i>"

    # 5. Clean source attribution
    if link:
        msg += f"\nSource: <a href='{link}'>{html.escape(covered_by)}</a>"
    else:
        msg += f"\nSource: {html.escape(covered_by)}"
    return msg.strip()


def dispatch_high_signal_stories(
    stories: List[Dict[str, Any]],
    min_score: int = 50,
    max_per_channel: int = 4
) -> Dict[str, Any]:
    """
    Scans analyzed stories and routes high-signal stories to their designated niche channel.
    Guarantees deduplication across 24/7 autonomous cycles and triggers instant Pro pagers.
    Operates in isolated sandbox: errors on one channel never affect other channels or the main pipeline.
    """
    from platforms.telegram_pro.threshold_pager import notify_pager_subscribers

    stats = {
        "routed": 0,
        "skipped_duplicate": 0,
        "skipped_no_channel": 0,
        "paged_subscribers": 0,
        "failed": 0,
        "by_channel": {}
    }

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
        ch_key = get_niche_key_for_channel_id(ch_id)
        sorted_stories = sorted(ch_stories, key=lambda s: s.get("virality_score", 0), reverse=True)

        dispatched_in_channel = 0
        for s in sorted_stories:
            if dispatched_in_channel >= max_per_channel:
                break

            sid = str(s.get("id")) if s.get("id") else str(abs(hash(s.get("title", ""))))[:12]

            # 24/7 Autonomous Deduplication Guard
            if is_story_dispatched(sid, ch_id):
                stats["skipped_duplicate"] += 1
                continue

            alert_text = format_tailored_alert(s, channel_key=ch_key)
            img_path = s.get("image_path")
            img_url = s.get("image_url") or s.get("lead_image_url")

            # Auto-generate dynamic dark-mode visual intelligence card if no custom photo
            if not img_path or not os.path.exists(img_path):
                try:
                    img_path = generate_briefing_card(s, channel_key=ch_key)
                except Exception as e:
                    print(f"[-] Visual card generation notice: {e}")

            kb = build_tailored_keyboard(s, channel_key=ch_key)

            success = send_telegram_alert(ch_id, alert_text, image_path=img_path, image_url=img_url, reply_markup=kb)
            if success:
                record_story_dispatch(sid, ch_id, s.get("virality_score", 0))
                stats["routed"] += 1
                dispatched_in_channel += 1
                stats["by_channel"][ch_id] = stats["by_channel"].get(ch_id, 0) + 1

                # Trigger Bespoke Signal Pager for matching Pro subscribers
                try:
                    paged = notify_pager_subscribers(s)
                    stats["paged_subscribers"] += paged
                except Exception as p_err:
                    print(f"[-] Pager notification notice: {p_err}")

                # Also mirror top breaking story to ALL_ACCESS VIP channel
                if vip_channel and vip_channel != ch_id and not is_story_dispatched(sid, vip_channel):
                    vip_text = format_tailored_alert(s, channel_key="ALL_ACCESS")
                    vip_kb = build_tailored_keyboard(s, channel_key="ALL_ACCESS")
                    vip_sent = send_telegram_alert(vip_channel, vip_text, image_path=img_path, image_url=img_url, reply_markup=vip_kb)
                    if vip_sent:
                        record_story_dispatch(sid, vip_channel, s.get("virality_score", 0))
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
