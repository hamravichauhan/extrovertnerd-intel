"""
ExtrovertNerd Public Channel Engine (@extrovertnerd)
Handles clean, reader-first public channel dispatches optimized for Telegram's News Feed:
1. 3x Daily Scheduled 6-Sector Roundups (Morning, Midday, Nightly) - Top 1 per sector
2. Immediate Breaking News Alerts (high-signal external stories)
Strictly zero emojis, no internal IDs/scores/tags, no 'Verified' filler, direct external source links only.
"""

import os
import html
import json
import time
import requests
from typing import List, Dict, Any, Optional
from vault import get_db_connection
from morning_pulse_engine import (
    get_clean_publisher_name,
    is_daily_edition_dispatched,
    record_daily_edition_dispatch,
)
from platforms.telegram_pro.dispatcher import is_story_dispatched, record_story_dispatch

TELEGRAM_API_BASE = "https://api.telegram.org/bot"

PUBLIC_SLOTS = {
    "MORNING_PULSE": {
        "title": "ExtrovertNerd Morning Pulse",
        "utc_time": "03:00",  # 08:30 IST
    },
    "MIDDAY_PULSE": {
        "title": "ExtrovertNerd Midday Pulse",
        "utc_time": "08:00",  # 13:30 IST
    },
    "EVENING_DIGEST": {
        "title": "ExtrovertNerd Nightly Wrap",
        "utc_time": "14:00",  # 19:30 IST
    },
}

SIX_SECTORS = [
    ("AI & Foundation Models", ["ai", "llm", "model", "openai", "anthropic", "deepmind", "neural"]),
    ("Cybersecurity & Zero-Days", ["security", "cve", "cyber", "hack", "zero-day", "malware", "breach"]),
    ("Startups & Venture Capital", ["startup", "raises", "funding", "series", "venture", "valuation", "million", "billion"]),
    ("Dev & Cloud Infrastructure", ["dev", "cloud", "github", "kubernetes", "linux", "rust", "api", "open source"]),
    ("DeepTech, Quantum & Space", ["space", "quantum", "orbit", "nasa", "satellite", "physics", "robot"]),
    ("Silicon, EVs & CleanTech", ["chip", "nvidia", "semiconductor", "gpu", "ev", "battery", "energy", "tesla", "electrek"]),
]


def get_public_channel_id() -> str:
    """Returns the configured public Telegram channel handle or ID."""
    return (os.getenv("TELEGRAM_CHANNEL_PUBLIC") or "@extrovertnerd").strip()


def get_bot_token() -> str:
    return (
        os.getenv("TELEGRAM_BOT_TOKEN")
        or os.getenv("TELEGRAM_PRO_BOT_TOKEN")
        or os.getenv("ELEGRAM_BOT_TOKEN")
        or ""
    ).strip()


def is_external_story(story: Dict[str, Any]) -> bool:
    """Ensures story has a real external HTTP(S) source URL (never internal extrovertnerd.com links)."""
    link = str(story.get("link") or story.get("primary_url") or "").strip().lower()
    if not link.startswith(("http://", "https://")):
        return False
    if "extrovertnerd" in link or "t.me/extrovertnerd" in link:
        return False
    return True


def get_public_6_sector_stories() -> List[Dict[str, Any]]:
    """Selects Top 1 external-source story from each of the 6 core tech sectors."""
    conn = get_db_connection()
    cur = conn.cursor()

    selected: List[Dict[str, Any]] = []
    seen_ids = set()

    for sector_name, keywords in SIX_SECTORS:
        clause = " OR ".join(["LOWER(category) LIKE ? OR LOWER(title) LIKE ?" for _ in keywords])
        params = [p for k in keywords for p in (f"%{k}%", f"%{k}%")]
        query = (
            f"SELECT * FROM stories WHERE ({clause}) "
            f"AND link LIKE 'http%' AND LOWER(link) NOT LIKE '%extrovertnerd%' "
            f"ORDER BY virality_score DESC, harvested_at DESC LIMIT 15"
        )
        cur.execute(query, params)
        for r in cur.fetchall():
            if r["id"] not in seen_ids:
                d = dict(r)
                d["sector_label"] = sector_name
                selected.append(d)
                seen_ids.add(r["id"])
                break

    if len(selected) < 6:
        cur.execute(
            "SELECT * FROM stories WHERE link LIKE 'http%' AND LOWER(link) NOT LIKE '%extrovertnerd%' "
            "ORDER BY virality_score DESC, harvested_at DESC LIMIT 20"
        )
        for r in cur.fetchall():
            if r["id"] not in seen_ids:
                d = dict(r)
                d["sector_label"] = d.get("category") or "Technology"
                selected.append(d)
                seen_ids.add(r["id"])
                if len(selected) >= 6:
                    break

    conn.close()
    return selected[:6]


def _first_sentence(text: str, max_chars: int = 180) -> str:
    clean = " ".join((text or "").split()).strip()
    if not clean:
        return ""
    if len(clean) <= max_chars:
        return clean.rstrip(".") + "."
    cut = clean[:max_chars].rsplit(" ", 1)[0]
    return cut.rstrip(".,;:") + "."


def format_public_edition_digest(stories: List[Dict[str, Any]], slot_code: str = "MORNING_PULSE") -> str:
    """Formats the clean 6-sector public channel digest (no 'Verified', no IDs, direct external links)."""
    slot_meta = PUBLIC_SLOTS.get(slot_code, PUBLIC_SLOTS["MORNING_PULSE"])
    msg = f"<b>{html.escape(slot_meta['title'])}</b>\n<i>Top 1 Story Across All 6 Tech Sectors</i>\n\n"

    for s in stories[:6]:
        sector = html.escape(s.get("sector_label") or s.get("category") or "Technology")
        title = html.escape((s.get("title") or "").strip())
        link = (s.get("link") or s.get("primary_url") or "").strip()
        pub = get_clean_publisher_name(s.get("source", ""), link)
        summary = _first_sentence(s.get("summary") or s.get("why_it_matters") or "", max_chars=165)

        msg += f"<b>{sector}</b>\n"
        msg += f"<b>{title}</b>\n"
        if summary and summary.lower().rstrip(".") != title.lower().rstrip("."):
            msg += f"{html.escape(summary)} — <a href='{link}'>{html.escape(pub)}</a>\n\n"
        else:
            why = _first_sentence(s.get("why_it_matters") or "", max_chars=165)
            if why:
                msg += f"{html.escape(why)} — <a href='{link}'>{html.escape(pub)}</a>\n\n"
            else:
                msg += f"Read more: <a href='{link}'>{html.escape(pub)}</a>\n\n"

    return msg.strip()


def format_public_breaking_alert(story: Dict[str, Any]) -> str:
    """Formats a clean, punchy immediate Breaking News alert with direct external source link."""
    title = html.escape((story.get("title") or "").strip())
    link = (story.get("link") or story.get("primary_url") or "").strip()
    pub = get_clean_publisher_name(story.get("source", ""), link)
    summary = _first_sentence(story.get("summary") or "", max_chars=220)
    why = _first_sentence(story.get("why_it_matters") or "", max_chars=200)

    lines = [f"<b>BREAKING: {title}</b>", ""]
    if summary and summary.lower().rstrip(".") != title.lower().rstrip("."):
        lines.append(html.escape(summary))
        lines.append("")
    if why:
        lines.append(f"<b>Why it matters:</b> {html.escape(why)}")
        lines.append("")
    lines.append(f"Source: <a href='{link}'>{html.escape(pub)}</a>")
    return "\n".join(lines).strip()


def _send_public_message(text: str, reply_markup: Optional[Dict[str, Any]] = None) -> bool:
    token = get_bot_token()
    channel_id = get_public_channel_id()
    if not token or not channel_id:
        return False
    payload: Dict[str, Any] = {
        "chat_id": channel_id,
        "text": text[:4090],
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup
    try:
        res = requests.post(f"{TELEGRAM_API_BASE}{token}/sendMessage", json=payload, timeout=10)
        return res.status_code == 200
    except Exception as e:
        print(f"[-] Public channel dispatch error ({channel_id}): {e}")
        return False


def dispatch_public_scheduled_edition(slot_code: str, dry_run: bool = False, force: bool = False) -> Dict[str, Any]:
    """Dispatches the 3x daily 6-sector roundup to the public channel."""
    channel_id = get_public_channel_id()
    today_str = time.strftime("%Y-%m-%d", time.gmtime())

    if not force and is_daily_edition_dispatched(today_str, f"PUB_{slot_code}", channel_id):
        return {"success": True, "skipped": True, "slot": slot_code}

    stories = get_public_6_sector_stories()
    if not stories:
        return {"success": False, "error": "No external stories available"}

    text = format_public_edition_digest(stories, slot_code=slot_code)
    kb = {
        "inline_keyboard": [[
            {"text": "[Open Full Deck in Bot]", "url": "https://t.me/extrovertNerd_news_bot?start=deck"},
            {"text": "[Listen 60s Podcast]", "url": "https://t.me/extrovertNerd_news_bot?start=podcast"},
        ]]
    }

    if dry_run:
        return {"success": True, "dry_run": True, "slot": slot_code, "preview": text}

    ok = _send_public_message(text, reply_markup=kb)
    if ok:
        record_daily_edition_dispatch(today_str, f"PUB_{slot_code}", channel_id, len(stories), "SUCCESS")
    return {"success": ok, "slot": slot_code, "stories": len(stories)}


def dispatch_public_breaking_news(
    stories: List[Dict[str, Any]],
    min_score: int = 88,
    max_posts: int = 2,
    dry_run: bool = False,
) -> int:
    """Immediately pushes breaking external-source stories to the public channel with deduplication."""
    channel_id = get_public_channel_id()
    if not channel_id or not stories:
        return 0

    candidates = [
        s for s in stories
        if (s.get("virality_score") or 0) >= min_score and is_external_story(s)
    ]
    candidates.sort(key=lambda s: s.get("virality_score", 0), reverse=True)

    posted = 0
    for s in candidates:
        if posted >= max_posts:
            break
        sid = str(s.get("id") or abs(hash(s.get("title", ""))))[:12]
        if is_story_dispatched(sid, channel_id):
            continue

        text = format_public_breaking_alert(s)
        kb = {
            "inline_keyboard": [[
                {"text": "[Read Full Story]", "url": (s.get("link") or s.get("primary_url") or "https://t.me/extrovertNerd_news_bot")},
                {"text": "[Get Daily Pulse]", "url": "https://t.me/extrovertNerd_news_bot?start=today"},
            ]]
        }

        if dry_run:
            posted += 1
            continue

        if _send_public_message(text, reply_markup=kb):
            record_story_dispatch(sid, channel_id, int(s.get("virality_score", 0)))
            posted += 1

    return posted
