"""
ExtrovertNerd Public Channel Engine (@extrovertnerd)
Handles clean, reader-first public channel dispatches optimized for Telegram's News Feed:
1. 3x Daily Scheduled 6-Sector Roundups (Morning, Midday, Nightly) - Top 1 per sector
2. Immediate Breaking News Alerts (high-signal external stories)
Strictly zero emojis, no internal IDs/scores/tags, no 'Verified' filler, direct external source links only.
"""

import os
import re
import html
import json
import time
import requests
from typing import List, Dict, Any, Optional
from vault import get_db_connection
from morning_pulse_engine import (
    get_clean_publisher_name,
    claim_daily_edition_dispatch,
    is_daily_edition_dispatched,
    record_daily_edition_dispatch,
)
from platforms.telegram_pro.dispatcher import (
    claim_story_dispatch,
    get_stable_story_id,
    is_story_dispatched,
    record_story_dispatch,
    release_story_dispatch_claim,
)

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


def _split_complete_sentences(text: str) -> List[str]:
    """Splits text into complete sentences ending with punctuation."""
    clean = " ".join((text or "").split()).strip()
    if not clean:
        return []
    parts = re.split(r"(?<=[.!?])\s+", clean)
    out = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if p[-1] not in ".!?":
            p = p.rstrip(",;:") + "."
        out.append(p)
    return out


def _is_headline_duplicate(title: str, sentence: str) -> bool:
    """Returns True if sentence repeats or heavily overlaps the headline."""
    t_norm = re.sub(r"[^a-z0-9\s]", "", (title or "").lower()).strip()
    s_norm = re.sub(r"[^a-z0-9\s]", "", (sentence or "").lower()).strip()
    if not t_norm or not s_norm:
        return False
    if s_norm == t_norm or s_norm.startswith(t_norm) or t_norm.startswith(s_norm):
        return True
    t_words = set(t_norm.split())
    s_words = set(s_norm.split())
    if not t_words:
        return False
    overlap = len(t_words & s_words) / float(len(t_words))
    return overlap >= 0.78


def _clean_takeaway(title: str, summary: str, why: str, max_chars: int = 190, max_sentences: int = 1) -> str:
    """Extracts 1-2 complete, non-duplicated sentences, trimmed cleanly at a period."""
    candidates = [s for s in _split_complete_sentences(summary) if not _is_headline_duplicate(title, s)]
    if not candidates and why:
        candidates = [s for s in _split_complete_sentences(why) if not _is_headline_duplicate(title, s)]
    if not candidates:
        return ""

    chosen: List[str] = []
    total_len = 0
    for s in candidates:
        if len(chosen) >= max_sentences:
            break
        if not chosen or (total_len + len(s) + 1 <= max_chars):
            chosen.append(s)
            total_len += len(s) + 1
        else:
            break

    # If the single chosen sentence is still overly long, prefer a shorter why_it_matters sentence
    if len(chosen) == 1 and len(chosen[0]) > max_chars + 40 and why:
        why_sents = [s for s in _split_complete_sentences(why) if not _is_headline_duplicate(title, s)]
        if why_sents and len(why_sents[0]) <= max_chars:
            return why_sents[0]

    return " ".join(chosen)


def _build_daily_signal_line(stories: List[Dict[str, Any]]) -> str:
    """Synthesizes a complete 1-line analyst takeaway connecting the day's top stories."""
    if not stories:
        return ""
    tags: List[str] = []
    for s in stories[:6]:
        sector = (s.get("sector_label") or s.get("category") or "Tech").split("&")[0].strip()
        entity = (s.get("primary_entity") or "").strip()
        if entity and entity.lower() not in ("unknown", "general", "tech"):
            tags.append(f"{sector} ({entity})")
        else:
            tags.append(sector)
        if len(tags) >= 3:
            break

    if len(tags) >= 3:
        return (
            f"<b>Today's Signal:</b> Momentum is accelerating across "
            f"{html.escape(tags[0])}, {html.escape(tags[1])}, and {html.escape(tags[2])}."
        )
    if len(tags) == 2:
        return (
            f"<b>Today's Signal:</b> Momentum is accelerating across "
            f"{html.escape(tags[0])} and {html.escape(tags[1])}."
        )
    return f"<b>Today's Signal:</b> Key developments tracked across {html.escape(tags[0])}."


def format_public_edition_digest(stories: List[Dict[str, Any]], slot_code: str = "MORNING_PULSE") -> str:
    """Formats the clean 6-sector public channel digest (no 'Verified', no IDs, complete sentences, engagement prompt)."""
    slot_meta = PUBLIC_SLOTS.get(slot_code, PUBLIC_SLOTS["MORNING_PULSE"])
    msg = f"<b>{html.escape(slot_meta['title'])}</b>\n<i>Top 1 Story Across All 6 Tech Sectors</i>\n\n"

    for s in stories[:6]:
        sector = html.escape(s.get("sector_label") or s.get("category") or "Technology")
        title_raw = (s.get("title") or "").strip()
        title = html.escape(title_raw)
        link = (s.get("link") or s.get("primary_url") or "").strip()
        pub = get_clean_publisher_name(s.get("source", ""), link)
        takeaway = _clean_takeaway(
            title_raw,
            s.get("summary") or "",
            s.get("why_it_matters") or "",
            max_chars=190,
            max_sentences=1,
        )

        from platforms.telegram_pro.config import safe_tg_href
        safe_lnk = safe_tg_href(link)
        msg += f"<b>{sector}</b>\n"
        msg += f"<b>{title}</b>\n"
        if takeaway and safe_lnk:
            msg += f"{html.escape(takeaway)} — <a href='{safe_lnk}'>{html.escape(pub)}</a>\n\n"
        elif takeaway:
            msg += f"{html.escape(takeaway)} — {html.escape(pub)}\n\n"
        elif safe_lnk:
            msg += f"Read more — <a href='{safe_lnk}'>{html.escape(pub)}</a>\n\n"
        else:
            msg += f"Read more — {html.escape(pub)}\n\n"

    signal_line = _build_daily_signal_line(stories[:6])
    if signal_line:
        msg += f"<blockquote>{html.escape(signal_line)}</blockquote>\n"
    portal_base = (os.getenv("PUBLIC_PORTAL_URL") or "https://extrovertnerd.ravichauhanbhai26.workers.dev").strip().rstrip("/")
    msg += f"\n<i>Live Funding, CVEs &amp; Heat Map:</i> <a href='{html.escape(portal_base, quote=True)}/intel'>Open Intel Hub</a>"
    return msg.strip()


def format_public_breaking_alert(story: Dict[str, Any]) -> str:
    """Formats a tight 3-line Breaking News alert with direct external source attribution."""
    sector = html.escape((story.get("sector_label") or story.get("category") or "Tech").strip())
    title_raw = (story.get("title") or "").strip()
    title = html.escape(title_raw)
    link = (story.get("link") or story.get("primary_url") or "").strip()
    pub = get_clean_publisher_name(story.get("source", ""), link)
    impact = _clean_takeaway(
        title_raw,
        story.get("summary") or "",
        story.get("why_it_matters") or "",
        max_chars=240,
        max_sentences=2,
    )
    if not impact:
        impact = _clean_takeaway(title_raw, story.get("why_it_matters") or "", "", max_chars=240, max_sentences=1)

    from platforms.telegram_pro.config import safe_tg_href
    safe_lnk = safe_tg_href(link)
    line1 = f"<b>BREAKING | {sector}</b>"
    line2 = f"<b>{title}</b>"
    if safe_lnk:
        line3 = f"{html.escape(impact)} — <a href='{safe_lnk}'>{html.escape(pub)}</a>" if impact else f"<a href='{safe_lnk}'>{html.escape(pub)}</a>"
    else:
        line3 = f"{html.escape(impact)} — {html.escape(pub)}" if impact else html.escape(pub)
    return f"{line1}\n{line2}\n{line3}"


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

    if not dry_run and not force:
        if not claim_daily_edition_dispatch(today_str, f"PUB_{slot_code}", channel_id):
            return {"success": True, "skipped": True, "slot": slot_code}
    elif dry_run and not force and is_daily_edition_dispatched(today_str, f"PUB_{slot_code}", channel_id):
        return {"success": True, "skipped": True, "slot": slot_code}

    stories = get_public_6_sector_stories()
    if not stories:
        if not dry_run and not force:
            record_daily_edition_dispatch(today_str, f"PUB_{slot_code}", channel_id, 0, "FAILED")
        return {"success": False, "error": "No external stories available"}

    text = format_public_edition_digest(stories, slot_code=slot_code)

    if dry_run:
        return {"success": True, "dry_run": True, "slot": slot_code, "preview": text}

    ok = _send_public_message(text)
    if ok:
        record_daily_edition_dispatch(today_str, f"PUB_{slot_code}", channel_id, len(stories), "SUCCESS")
    else:
        record_daily_edition_dispatch(today_str, f"PUB_{slot_code}", channel_id, len(stories), "FAILED")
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
        sid = get_stable_story_id(s)
        short_sid = sid[:12]

        text = format_public_breaking_alert(s)
        portal_base = (os.getenv("PUBLIC_PORTAL_URL") or "https://extrovertnerd.ravichauhanbhai26.workers.dev").strip().rstrip("/")
        full_sid = str(s.get("id") or "")
        web_url = f"{portal_base}/story/{full_sid}" if full_sid else portal_base
        kb = {
            "inline_keyboard": [[
                {"text": "[Read on Web]", "url": web_url},
                {"text": "[Ask AI]", "url": f"https://t.me/extrovertNerd_news_bot?start=ask_{short_sid}"},
            ]]
        }

        if dry_run:
            if is_story_dispatched(sid, channel_id):
                continue
            posted += 1
            continue

        if not claim_story_dispatch(sid, channel_id, int(s.get("virality_score", 0))):
            continue
        if _send_public_message(text, reply_markup=kb):
            posted += 1
        else:
            release_story_dispatch_claim(sid, channel_id)

    return posted
