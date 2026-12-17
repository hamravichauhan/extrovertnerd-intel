"""
ExtrovertNerd Scheduled Intelligence Editions Engine
Autonomous multi-edition front-page intelligence synthesizer & broadcaster:
1. Four daily institutional editions aligned with global market openings:
   - 03:00 UTC / 08:30 IST: Morning Pulse & Early Research Wire
   - 08:00 UTC / 13:30 IST: Midday Pulse & Fast-Moving Tech Velocity
   - 14:00 UTC / 19:30 IST: Evening Global Digest & Venture / Threat Wrap
   - 17:00 UTC / 22:30 IST: Nightly Top 10 Executive Briefing
2. Computes Macro Indicators (Tech velocity, Signal density, CVE severity, Story Arcs).
3. Synthesizes studio-grade spoken executive audio podcast.
4. Compiles institutional B2B Executive Intelligence PDF Dossier.
5. Dispatches multi-asset package to the ExtrovertNerd VIP Master Radar channel.

STRICT DESIGN: Zero emojis, 100% ExtrovertNerd branded.
"""

import os
import sys
import time
import html
import json
import sqlite3
import urllib.parse
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

from vault import get_db_connection, get_vault_stats
from platforms.telegram_pro.config import NICHE_CATALOG
from platforms.telegram_pro.dispatcher import send_telegram_alert, send_telegram_document
from platforms.telegram_pro.audio_narrator import synthesize_daily_briefing_audio, send_telegram_audio
from report_generator import generate_daily_report

KNOWN_OUTLETS = {
    "techcrunch.com": "TechCrunch",
    "venturebeat.com": "VentureBeat",
    "arstechnica.com": "Ars Technica",
    "theverge.com": "The Verge",
    "spacenews.com": "SpaceNews",
    "sciencedaily.com": "ScienceDaily",
    "reuters.com": "Reuters",
    "bloomberg.com": "Bloomberg",
    "wsj.com": "Wall Street Journal",
    "ft.com": "Financial Times",
    "github.com": "GitHub Trending",
    "arxiv.org": "arXiv Research",
    "huggingface.co": "Hugging Face",
    "news.ycombinator.com": "Hacker News",
    "coindesk.com": "CoinDesk",
    "electrek.co": "Electrek",
    "techinasia.com": "Tech in Asia",
    "nature.com": "Nature",
    "technologyreview.com": "MIT Tech Review",
    "bleepingcomputer.com": "BleepingComputer",
    "krebsonsecurity.com": "KrebsOnSecurity",
    "darkreading.com": "Dark Reading",
    "zdnet.com": "ZDNet",
    "wired.com": "Wired"
}


def get_clean_publisher_name(raw_source: str, link: str = "") -> str:
    """
    Resolves human-readable, verified publication name from URL domain or raw source string.
    Removes internal RSS directory tags like 'Startups' or 'AI News & Artificial Intelligence'.
    """
    if link:
        try:
            netloc = urllib.parse.urlparse(link).netloc.lower().replace("www.", "")
            for domain, brand in KNOWN_OUTLETS.items():
                if domain in netloc:
                    return brand
            if netloc:
                parts = netloc.split(".")
                if len(parts) >= 2:
                    return parts[-2].capitalize()
                return netloc.capitalize()
        except Exception:
            pass

    generic_tags = {
        "startups", "ai news & artificial intelligence", "tech & web culture",
        "feed", "wire", "news", "technology", "rss"
    }
    cleaned = (raw_source or "").strip()
    if cleaned.lower() in generic_tags or not cleaned:
        return "Verified Tech Wire"
    return cleaned


def get_balanced_pulse_stories(limit: int = 5) -> List[Dict[str, Any]]:
    """
    Pulls exactly ONE verified breakthrough signal from each of the 5 core sectors:
    1. AI & Foundation Models
    2. Cybersecurity & Zero-Days
    3. Startups & Venture Capital
    4. Dev, Cloud & Systems Infrastructure
    5. DeepTech, Quantum & Space
    Falls back gracefully if any sector has no items in the current cycle.
    """
    conn = get_db_connection()
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    sectors = [
        ("AI & Foundation Models", ["ai", "model", "neural", "llm", "gpt", "anthropic", "openai", "inference"]),
        ("Cybersecurity & Zero-Days", ["security", "hack", "exploit", "cve", "cyber", "vulnerability", "malware"]),
        ("Startups & Venture Capital", ["startup", "raises", "funding", "round", "valuation", "seed", "series", "venture", "acquisition", "m&a"]),
        ("Dev & Cloud Infrastructure", ["dev", "cloud", "linux", "database", "infrastructure", "kubernetes", "api", "compiler", "silicon", "chip", "hardware"]),
        ("DeepTech, Quantum & Space", ["space", "quantum", "orbit", "nasa", "satellite", "physics", "robot", "energy", "clean"])
    ]

    selected: List[Dict[str, Any]] = []
    seen_ids = set()

    for sector_name, keywords in sectors:
        clause = " OR ".join(["LOWER(category) LIKE ? OR LOWER(title) LIKE ?" for _ in keywords])
        params = []
        for k in keywords:
            params.extend([f"%{k}%", f"%{k}%"])
        query = f"SELECT * FROM stories WHERE ({clause}) ORDER BY virality_score DESC, harvested_at DESC LIMIT 15"
        cur.execute(query, params)
        rows = cur.fetchall()
        chosen = None
        for r in rows:
            if r["id"] not in seen_ids:
                chosen = dict(r)
                chosen["sector_label"] = sector_name
                seen_ids.add(r["id"])
                break
        if chosen:
            selected.append(chosen)

    # Fill up to limit with top general stories if any sector was empty
    if len(selected) < limit:
        cur.execute("""
            SELECT * FROM stories
            ORDER BY virality_score DESC, harvested_at DESC LIMIT 20
        """)
        for r in cur.fetchall():
            if r["id"] not in seen_ids:
                d = dict(r)
                d["sector_label"] = d.get("category", "General Tech")
                selected.append(d)
                seen_ids.add(r["id"])
                if len(selected) >= limit:
                    break

    conn.close()
    return selected[:limit]

DAILY_EDITIONS = {
    "MORNING_PULSE": {
        "title": "MORNING PULSE",
        "subtitle": "Early Research, arXiv & Overnight Global Wire",
        "utc_time": "03:00",
        "ist_time": "08:30 IST",
        "slot_label": "03:00 UTC / 08:30 IST",
        "watch_points": [
            "Hardware compute constraints driving algorithmic FP8/FP4 optimization.",
            "Enterprise security teams patching CVSS 9.0+ remote execution advisories.",
            "Pre-print frontier research papers moving into OSS implementation."
        ]
    },
    "MIDDAY_PULSE": {
        "title": "MIDDAY INTELLIGENCE PULSE",
        "subtitle": "Fast-Moving Tech Velocity & European Market Wrap",
        "utc_time": "08:00",
        "ist_time": "13:30 IST",
        "slot_label": "08:00 UTC / 13:30 IST",
        "watch_points": [
            "Surging open-source repositories and Hacker News developer debates.",
            "Early-stage venture rounds and seed commitments across frontier AI.",
            "Real-time CVE weaponization and threat telemetry reports."
        ]
    },
    "EVENING_DIGEST": {
        "title": "EVENING GLOBAL DIGEST",
        "subtitle": "US Market Ingestion, Venture Flow & Infrastructure Shifts",
        "utc_time": "14:00",
        "ist_time": "19:30 IST",
        "slot_label": "14:00 UTC / 19:30 IST",
        "watch_points": [
            "Major tech earnings, compute capital expenditures and datacenter power contracts.",
            "Cross-domain convergence between foundation model labs and silicon suppliers.",
            "Antitrust regulatory updates and sovereign cloud infrastructure policies."
        ]
    },
    "NIGHTLY_TOP10": {
        "title": "NIGHTLY TOP 10 EXECUTIVE BRIEFING",
        "subtitle": "Complete 24-Hour Verified Signal Recap & Story Arc Progressions",
        "utc_time": "17:00",
        "ist_time": "22:30 IST",
        "slot_label": "17:00 UTC / 22:30 IST",
        "watch_points": [
            "Consolidated multi-source stories verified across 3+ independent newsrooms.",
            "Key engineering and architectural decisions impacting Q1 production stacks.",
            "Permanent vault index updates for tomorrow's first-mover advantage."
        ]
    }
}


_EDITIONS_INIT_DB_PATH: Optional[str] = None


def init_daily_editions_db():
    """Ensures ledger table exists for tracking scheduled edition dispatches."""
    global _EDITIONS_INIT_DB_PATH
    import vault as _v
    cur_db = _v.DB_PATH
    if _EDITIONS_INIT_DB_PATH == cur_db and os.path.exists(cur_db):
        return
    conn = get_db_connection()
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_edition_dispatches (
                date_str TEXT,
                slot_code TEXT,
                channel_id TEXT,
                dispatched_at TEXT,
                story_count INTEGER,
                status TEXT,
                PRIMARY KEY (date_str, slot_code, channel_id)
            );
        """)
        conn.commit()
        _EDITIONS_INIT_DB_PATH = cur_db
    finally:
        conn.close()


def is_daily_edition_dispatched(date_str: str, slot_code: str, channel_id: str) -> bool:
    """Checks whether an edition was already claimed/dispatched (or recently failed within 15m)."""
    init_daily_editions_db()
    conn = get_db_connection()
    try:
        row = conn.execute("""
            SELECT status, dispatched_at FROM daily_edition_dispatches
            WHERE date_str = ? AND slot_code = ? AND channel_id = ?
        """, (date_str, slot_code, channel_id)).fetchone()
        if not row:
            return False
        st = str(row["status"] or "")
        if st in ("SUCCESS", "IN_PROGRESS", "PARTIAL"):
            return True
        if st == "FAILED":
            try:
                dt = datetime.strptime(str(row["dispatched_at"]), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                if (datetime.now(timezone.utc) - dt).total_seconds() < 900:
                    return True
            except Exception:
                return True
        return False
    finally:
        conn.close()


def claim_daily_edition_dispatch(date_str: str, slot_code: str, channel_id: str, story_count: int = 0) -> bool:
    """Atomically claims an edition dispatch slot before sending any assets."""
    init_daily_editions_db()
    conn = get_db_connection()
    try:
        now_str = time.strftime("%Y-%m-%d %H:%M:%S")
        row = conn.execute("""
            SELECT status, dispatched_at FROM daily_edition_dispatches
            WHERE date_str = ? AND slot_code = ? AND channel_id = ?
        """, (date_str, slot_code, channel_id)).fetchone()
        if row:
            st = str(row["status"] or "")
            if st in ("SUCCESS", "IN_PROGRESS", "PARTIAL"):
                return False
            if st == "FAILED":
                try:
                    dt = datetime.strptime(str(row["dispatched_at"]), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                    if (datetime.now(timezone.utc) - dt).total_seconds() < 900:
                        return False
                except Exception:
                    return False
                cur = conn.execute("""
                    UPDATE daily_edition_dispatches
                    SET status = 'IN_PROGRESS', dispatched_at = ?, story_count = ?
                    WHERE date_str = ? AND slot_code = ? AND channel_id = ? AND status = 'FAILED'
                """, (now_str, story_count, date_str, slot_code, channel_id))
                conn.commit()
                return (cur.rowcount or 0) == 1
        cur = conn.execute("""
            INSERT OR IGNORE INTO daily_edition_dispatches
            (date_str, slot_code, channel_id, dispatched_at, story_count, status)
            VALUES (?, ?, ?, ?, ?, 'IN_PROGRESS')
        """, (date_str, slot_code, channel_id, now_str, story_count))
        conn.commit()
        return (cur.rowcount or 0) == 1
    finally:
        conn.close()


def record_daily_edition_dispatch(date_str: str, slot_code: str, channel_id: str, story_count: int, status: str = "SUCCESS"):
    """Logs the edition dispatch into the permanent vault."""
    init_daily_editions_db()
    conn = get_db_connection()
    try:
        now_str = time.strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("""
            INSERT OR REPLACE INTO daily_edition_dispatches
            (date_str, slot_code, channel_id, dispatched_at, story_count, status)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (date_str, slot_code, channel_id, now_str, story_count, status))
        conn.commit()
    finally:
        conn.close()


def determine_current_edition_slot(now_dt: Optional[datetime] = None) -> str:
    """
    Determines which edition slot is appropriate based on the current UTC time.
    Slots are targeted at 03:00, 08:00, 14:00, 17:00 UTC.
    """
    now = now_dt or datetime.now(timezone.utc)
    hour = now.hour
    minute = now.minute
    total_min = hour * 60 + minute

    # Slots in minutes from midnight:
    # 03:00 -> 180 min
    # 08:00 -> 480 min
    # 14:00 -> 840 min
    # 17:00 -> 1020 min
    if total_min < 330:  # Before 05:30 UTC -> MORNING_PULSE
        return "MORNING_PULSE"
    elif total_min < 660:  # 05:30 - 11:00 UTC -> MIDDAY_PULSE
        return "MIDDAY_PULSE"
    elif total_min < 930:  # 11:00 - 15:30 UTC -> EVENING_DIGEST
        return "EVENING_DIGEST"
    else:  # 15:30+ UTC -> NIGHTLY_TOP10
        return "NIGHTLY_TOP10"


def generate_edition_digest(stories: List[Dict[str, Any]], slot_code: str = "MORNING_PULSE") -> str:
    """Formats an Axios/Bloomberg-grade front-page text briefing with strictly zero emojis."""
    edition_meta = DAILY_EDITIONS.get(slot_code, DAILY_EDITIONS["MORNING_PULSE"])
    date_str = time.strftime("%A, %d %B %Y", time.gmtime())
    stats = get_vault_stats()

    msg = (
        f"<b>[EXTROVERTNERD {edition_meta['title']}]</b>\n"
        f"<i>{date_str} | {edition_meta['slot_label']} Edition</i>\n"
        f"<i>{edition_meta['subtitle']}</i>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"<b>MACRO TECH TELEMETRY:</b>\n"
        f"• <b>Active Story Arcs:</b> <code>{stats.get('active_arcs', 0)} In Progress</code>\n"
        f"• <b>Vault Story Pool:</b> <code>{stats.get('total_stories', 0)} Indexed</code>\n\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>TOP EXECUTIVE INTELLIGENCE:</b>\n\n"
    )

    for idx, s in enumerate(stories[:5]):
        num_str = f"[{idx+1:02d}]"
        title = html.escape(s.get("title", ""))
        sector_name = s.get("sector_label") or s.get("category", "Tech")
        score = s.get("virality_score", 95)
        summary = s.get("summary", "")
        from platforms.telegram_pro.config import safe_tg_href
        link = s.get("link") or s.get("primary_url") or ""
        publisher = get_clean_publisher_name(s.get("source", ""), link)
        safe_lnk = safe_tg_href(link)
        source_anchor = f"<a href='{safe_lnk}'>{html.escape(publisher)}</a>" if safe_lnk else html.escape(publisher)

        msg += f"<b>{num_str} [{html.escape(str(sector_name).upper())}]</b>\n"
        msg += f"<b>{title}</b>\n"
        if summary:
            clean_summary = summary.rstrip(" .…")
            msg += f"   └ <i>{html.escape(clean_summary)}</i>\n"

        metrics = s.get("metrics")
        if isinstance(metrics, str):
            try:
                metrics = json.loads(metrics)
            except Exception:
                metrics = []
        if metrics and isinstance(metrics, list):
            clean_m = [f"<code>{html.escape(str(m))}</code>" for m in metrics[:3]]
            msg += f"   [Metrics: {' • '.join(clean_m)}]\n"

        msg += f"   <i>Signal: {score}/100 | Source: {source_anchor}</i>\n\n"

    msg += "━━━━━━━━━━━━━━━━━━━━━━\n"
    msg += "<b>WHAT TO WATCH IN THIS CYCLE:</b>\n"
    for wp in edition_meta["watch_points"]:
        msg += f"• {wp}\n"
    msg += "\n"
    msg += (
        "<i>[Institutional Intelligence Package] Spoken audio podcast & PDF dossier attached below.</i>\n\n"
        "<b>ExtrovertNerd Tech Intelligence</b> | @extrovertNerd_news_bot"
    )
    return msg


def generate_morning_pulse_digest(stories: List[Dict[str, Any]]) -> str:
    """Backward compatibility alias for MORNING_PULSE digest."""
    return generate_edition_digest(stories, slot_code="MORNING_PULSE")


def dispatch_scheduled_edition(
    slot_code: Optional[str] = None,
    target_channel_id: Optional[str] = None,
    force: bool = False
) -> Dict[str, Any]:
    """
    Executes the complete Scheduled Edition dispatch workflow:
    1. Resolves edition slot (Morning, Midday, Evening, Nightly)
    2. Checks deduplication ledger so each slot fires only once per day
    3. Fetches 5 balanced sector stories from the permanent vault
    4. Dispatches zero-emoji front page alert with interactive keyboard
    5. Synthesizes and dispatches 60-second executive audio briefing podcast
    6. Compiles and dispatches institutional B2B PDF dossier
    7. Records successful dispatch in the permanent vault
    """
    resolved_slot = slot_code or determine_current_edition_slot()
    edition_meta = DAILY_EDITIONS.get(resolved_slot, DAILY_EDITIONS["MORNING_PULSE"])

    channel_id = (
        target_channel_id
        or os.getenv("TELEGRAM_VIP_CHANNEL_ID")
        or os.getenv("TELEGRAM_CHANNEL_VIP")
        or NICHE_CATALOG["ALL_ACCESS"]["channel_id"]
    )
    if not channel_id:
        print(f"[-] [Scheduled Edition] No target channel configured for {resolved_slot}.")
        return {"success": False, "error": "No channel ID configured"}

    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    if not force:
        if not claim_daily_edition_dispatch(today_str, resolved_slot, channel_id):
            print(f"[*] [Scheduled Edition] {resolved_slot} already claimed/dispatched for {today_str} to {channel_id}. Skipping.")
            return {"success": True, "skipped": True, "reason": "Already dispatched or in progress"}

    rows = get_balanced_pulse_stories(limit=5)
    if not rows:
        print("[-] [Scheduled Edition] No stories available in vault to build edition.")
        if not force:
            record_daily_edition_dispatch(today_str, resolved_slot, channel_id, 0, "FAILED")
        return {"success": False, "error": "Empty vault"}

    print(f"\n[Scheduled Edition] Dispatching [{resolved_slot}] ({edition_meta['slot_label']}) to {channel_id}...")

    results = {"front_page": False, "audio_podcast": False, "pdf_dossier": False}

    # 1. Dispatch Front-Page Text Alert
    pulse_text = generate_edition_digest(rows, slot_code=resolved_slot)
    share_kb = {
        "inline_keyboard": [
            [
                {"text": "[Open Interactive Terminal]", "url": "https://t.me/extrovertNerd_news_bot?start=deck"},
                {"text": "[Listen Audio Podcast]", "url": "https://t.me/extrovertNerd_news_bot?start=podcast"}
            ]
        ]
    }
    results["front_page"] = send_telegram_alert(channel_id, pulse_text, reply_markup=share_kb)

    # 2. Synthesize & Dispatch Audio Podcast (60s)
    try:
        mp3_path = synthesize_daily_briefing_audio(rows)
        if mp3_path and os.path.exists(mp3_path):
            date_str = time.strftime("%A, %d %b %Y", time.gmtime())
            results["audio_podcast"] = send_telegram_audio(
                chat_id=channel_id,
                audio_path=mp3_path,
                caption=f"<b>[EXTROVERTNERD AUDIO BRIEFING]</b>\n<i>{date_str} - {edition_meta['title']}</i>",
                title=f"{edition_meta['title']} ({date_str})",
                performer="ExtrovertNerd Tech Intelligence"
            )
        else:
            print("[-] [Scheduled Edition] Local audio synthesis not available (say/ffmpeg absent). Skipping audio.")
    except Exception as e:
        print(f"[-] [Scheduled Edition] Audio error: {e}")

    # 3. Compile & Dispatch B2B PDF Dossier
    try:
        pdf_path = generate_daily_report()
        if pdf_path and os.path.exists(pdf_path):
            date_str = time.strftime("%Y-%m-%d")
            results["pdf_dossier"] = send_telegram_document(
                channel_id=channel_id,
                document_path=pdf_path,
                caption=f"<b>[EXTROVERTNERD INSTITUTIONAL INTELLIGENCE DOSSIER ({date_str})]</b>"
            )
        else:
            print("[-] [Scheduled Edition] PDF dossier generation returned empty path.")
    except Exception as e:
        print(f"[-] [Scheduled Edition] PDF dossier error: {e}")

    if results["front_page"]:
        record_daily_edition_dispatch(today_str, resolved_slot, channel_id, len(rows), "SUCCESS")
        print(f"[OK] [Scheduled Edition] {resolved_slot} successfully dispatched! Status: {results}")
        return {"success": True, "results": results, "slot": resolved_slot}
    elif results["audio_podcast"] or results["pdf_dossier"]:
        record_daily_edition_dispatch(today_str, resolved_slot, channel_id, len(rows), "PARTIAL")
        print(f"[-] [Scheduled Edition] {resolved_slot} partial dispatch (front_page failed; marked PARTIAL to prevent duplicate media loop). Status: {results}")
        return {"success": False, "partial": True, "results": results, "slot": resolved_slot}
    else:
        record_daily_edition_dispatch(today_str, resolved_slot, channel_id, len(rows), "FAILED")
        print(f"[-] [Scheduled Edition] {resolved_slot} front-page dispatch failed. Status: {results}")
        return {"success": False, "results": results, "slot": resolved_slot}


def dispatch_morning_pulse(target_channel_id: Optional[str] = None) -> Dict[str, Any]:
    """Backward compatibility wrapper."""
    return dispatch_scheduled_edition(slot_code="MORNING_PULSE", target_channel_id=target_channel_id, force=True)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="ExtrovertNerd Scheduled Intelligence Editions Broadcaster")
    parser.add_argument("--broadcast", action="store_true", help="Dispatches current edition directly to Telegram channel")
    parser.add_argument("--slot", type=str, default=None, choices=["MORNING_PULSE", "MIDDAY_PULSE", "EVENING_DIGEST", "NIGHTLY_TOP10"], help="Specific edition slot to dispatch")
    parser.add_argument("--force", action="store_true", help="Force dispatch even if already dispatched today")
    args = parser.parse_args()

    if args.broadcast:
        res = dispatch_scheduled_edition(slot_code=args.slot, force=args.force)
        print(f"Dispatch Outcome: {res}")
    else:
        slot = args.slot or determine_current_edition_slot()
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT * FROM stories ORDER BY virality_score DESC LIMIT 5")
        rows = [dict(r) for r in cur.fetchall()]
        conn.close()
        print(generate_edition_digest(rows, slot_code=slot))
