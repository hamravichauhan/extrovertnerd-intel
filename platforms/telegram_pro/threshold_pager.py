"""
ExtrovertNerd Bespoke Signal Threshold Pager Engine
Allows executives, CISOs, and venture partners to set custom high-conviction alert thresholds:
- Minimum Funding Floor ($10M, $50M, $100M+)
- Minimum CVSS Vulnerability Severity (7.0, 9.0+ Critical)
- Frontier AI Scale Filter (MoE / 70B+ Weights Only)
- Orbital & Space Mission Trials
STRICT DESIGN: Zero emojis, institutional typography.
"""

import os
import re
import time
import html
import json
import sqlite3
from typing import Dict, Any, Optional
from vault import get_db_connection

_PAGER_INIT_DB_PATH: Optional[str] = None


def init_pager_db():
    """Initializes user signal pager threshold preferences and dispatch log in tech vault."""
    global _PAGER_INIT_DB_PATH
    import vault as _v
    cur_db = _v.DB_PATH
    if _PAGER_INIT_DB_PATH == cur_db and os.path.exists(cur_db):
        return
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
        CREATE TABLE IF NOT EXISTS user_pager_filters (
            user_id INTEGER PRIMARY KEY,
            min_deal_millions INTEGER DEFAULT 20,
            min_cvss REAL DEFAULT 8.5,
            frontier_ai_only INTEGER DEFAULT 1,
            space_trials_only INTEGER DEFAULT 1,
            pager_active INTEGER DEFAULT 1,
            updated_at TEXT
        );
        """)
        cur.execute("""
        CREATE TABLE IF NOT EXISTS pager_dispatches (
            user_id INTEGER,
            story_id TEXT,
            paged_at TEXT,
            PRIMARY KEY (user_id, story_id)
        );
        """)
        cur.execute("""
        CREATE TABLE IF NOT EXISTS user_watchlist (
            user_id INTEGER NOT NULL,
            keyword TEXT NOT NULL,
            created_at TEXT,
            PRIMARY KEY (user_id, keyword)
        );
        """)
        conn.commit()
        _PAGER_INIT_DB_PATH = cur_db
    finally:
        conn.close()


def add_watch_keyword(user_id: int, keyword: str) -> bool:
    clean = keyword.strip().lower()
    if len(clean) < 2:
        return False
    init_pager_db()
    conn = get_db_connection()
    conn.execute(
        "INSERT OR IGNORE INTO user_watchlist (user_id, keyword, created_at) VALUES (?, ?, ?)",
        (user_id, clean, time.strftime("%Y-%m-%d %H:%M:%S"))
    )
    conn.commit()
    conn.close()
    return True


def remove_watch_keyword(user_id: int, keyword: str) -> bool:
    clean = keyword.strip().lower()
    init_pager_db()
    conn = get_db_connection()
    cur = conn.execute("DELETE FROM user_watchlist WHERE user_id = ? AND keyword = ?", (user_id, clean))
    deleted = cur.rowcount > 0
    conn.commit()
    conn.close()
    return deleted


def list_watch_keywords(user_id: int) -> list:
    init_pager_db()
    conn = get_db_connection()
    rows = conn.execute("SELECT keyword FROM user_watchlist WHERE user_id = ? ORDER BY created_at DESC", (user_id,)).fetchall()
    conn.close()
    return [r[0] for r in rows]


def story_matches_watchlist(story: Dict[str, Any], user_id: int) -> bool:
    keywords = list_watch_keywords(user_id)
    if not keywords:
        return False
    blob = " ".join([
        str(story.get("title", "")),
        str(story.get("summary", "")),
        str(story.get("primary_entity", "")),
        str(story.get("why_it_matters", ""))
    ]).lower()
    return any(kw in blob for kw in keywords)


def get_user_pager_filters(user_id: int) -> Dict[str, Any]:
    """Retrieves current threshold configurations for the user."""
    init_pager_db()
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT min_deal_millions, min_cvss, frontier_ai_only, space_trials_only, pager_active FROM user_pager_filters WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    conn.close()

    if not row:
        return {
            "min_deal_millions": 20,
            "min_cvss": 8.5,
            "frontier_ai_only": 1,
            "space_trials_only": 1,
            "pager_active": 1
        }

    return {
        "min_deal_millions": row[0],
        "min_cvss": row[1],
        "frontier_ai_only": row[2],
        "space_trials_only": row[3],
        "pager_active": row[4]
    }


def toggle_pager_filter(user_id: int, setting_key: str) -> Dict[str, Any]:
    """Toggles or steps a threshold parameter."""
    prefs = get_user_pager_filters(user_id)
    now_iso = time.strftime("%Y-%m-%d %H:%M:%S")

    if setting_key == "deal":
        # Cycle: 10 -> 20 -> 50 -> 100 -> 10
        steps = [10, 20, 50, 100]
        cur_val = prefs["min_deal_millions"]
        next_val = steps[(steps.index(cur_val) + 1) % len(steps)] if cur_val in steps else 20
        prefs["min_deal_millions"] = next_val

    elif setting_key == "cvss":
        # Cycle: 7.0 -> 8.5 -> 9.5 -> 7.0
        steps = [7.0, 8.5, 9.5]
        cur_val = prefs["min_cvss"]
        next_val = steps[(steps.index(cur_val) + 1) % len(steps)] if cur_val in steps else 8.5
        prefs["min_cvss"] = next_val

    elif setting_key == "ai":
        prefs["frontier_ai_only"] = 0 if prefs["frontier_ai_only"] else 1

    elif setting_key == "space":
        prefs["space_trials_only"] = 0 if prefs["space_trials_only"] else 1

    elif setting_key == "active":
        prefs["pager_active"] = 0 if prefs["pager_active"] else 1

    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        INSERT OR REPLACE INTO user_pager_filters (user_id, min_deal_millions, min_cvss, frontier_ai_only, space_trials_only, pager_active, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (user_id, prefs["min_deal_millions"], prefs["min_cvss"], prefs["frontier_ai_only"], prefs["space_trials_only"], prefs["pager_active"], now_iso))
    conn.commit()
    conn.close()

    return prefs


def format_pager_menu(user_id: int) -> str:
    """Formats the interactive pager terminal view."""
    prefs = get_user_pager_filters(user_id)
    p_status = "ACTIVE [HIGH-SIGNAL PAGING]" if prefs["pager_active"] else "MUTED"
    ai_status = "STRICT FRONTIER (>70B / MoE)" if prefs["frontier_ai_only"] else "ALL AI"
    space_status = "ORBITAL & QUANTUM" if prefs["space_trials_only"] else "ALL SPACE"

    msg = (
        f"<b>[EXTROVERTNERD BESPOKE SIGNAL PAGER CONTROL]</b>\n"
        f"Subscriber ID: <code>{user_id}</code> | Terminal Status: {p_status}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"<b>CONFIGURED INSTITUTIONAL THRESHOLDS:</b>\n"
        f"• <b>Venture Capital Deal Floor:</b> <code>${prefs['min_deal_millions']}M+</code>\n"
        f"• <b>Cybersecurity CVSS Floor:</b> <code>{prefs['min_cvss']}+ Severity</code>\n"
        f"• <b>Frontier AI Filter:</b> <code>{ai_status}</code>\n"
        f"• <b>DeepTech Telemetry:</b> <code>{space_status}</code>\n\n"
        f"<b>OPERATIONAL MECHANIC:</b>\n"
        f"When an event breaches your configured threshold, ExtrovertNerd bypasses channel lag "
        f"and delivers an instant, formatted briefing directly to your private terminal.\n\n"
        f"Tap the threshold toggles below to adjust your signal filters in real time.\n\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<i>ExtrovertNerd Private Terminal Pager</i>"
    )
    return msg


def build_pager_keyboard(user_id: int) -> Dict[str, Any]:
    """Builds interactive inline buttons reflecting current threshold state."""
    prefs = get_user_pager_filters(user_id)

    deal_btn = f"[Deal Floor: ${prefs['min_deal_millions']}M+]"
    cvss_btn = f"[CVSS Floor: {prefs['min_cvss']}+]"
    ai_btn = "[Frontier AI: STRICT]" if prefs["frontier_ai_only"] else "[Frontier AI: ALL]"
    space_btn = "[Space: ORBITAL]" if prefs["space_trials_only"] else "[Space: ALL]"
    status_btn = "[Pager: ACTIVE]" if prefs["pager_active"] else "[Pager: MUTED]"

    buttons = [
        [
            {"text": deal_btn, "callback_data": "pgr_deal"},
            {"text": cvss_btn, "callback_data": "pgr_cvss"}
        ],
        [
            {"text": ai_btn, "callback_data": "pgr_ai"},
            {"text": space_btn, "callback_data": "pgr_space"}
        ],
        [
            {"text": status_btn, "callback_data": "pgr_active"}
        ],
        [
            {"text": "[Back to Main Terminal]", "callback_data": "menu_main"}
        ]
    ]
    return {"inline_keyboard": buttons}


def story_matches_pager_filters(story: Dict[str, Any], user_id: int) -> bool:
    """Verifies if an incoming story breaches the subscriber's custom alert criteria."""
    prefs = get_user_pager_filters(user_id)
    if not prefs["pager_active"]:
        return False

    cat = (story.get("category") or "").lower()
    text = f"{story.get('title', '')} {story.get('summary', '')}"

    # Check Venture deals
    if any(k in cat for k in ["venture", "startup", "funding"]):
        amt_match = re.search(r"\$(\d+(?:\.\d+)?)\s*([BMKbmk])\b", text)
        if amt_match:
            val = float(amt_match.group(1))
            u = amt_match.group(2).upper()
            mult = 1000 if u == "B" else 1 if u == "M" else 0.001
            total_m = val * mult
            return total_m >= prefs["min_deal_millions"]

    # Check Cybersecurity CVSS
    if any(k in cat for k in ["security", "cve", "threat"]):
        cvss_match = re.search(r"\bCVSS\s*[:=]?\s*(\d+(?:\.\d+)?)", text, re.I)
        if cvss_match:
            score = float(cvss_match.group(1))
            return score >= prefs["min_cvss"]
        if "critical" in text.lower() or "zero-day" in text.lower():
            return True

    # Check Frontier AI
    if "ai" in cat:
        if prefs["frontier_ai_only"]:
            return any(k in text.lower() for k in ["moe", "fp8", "reasoning", "70b", "trillion", "gpt-5", "claude 3.7", "deepseek"])
        return True

    # High signal generic fallback
    return story.get("virality_score", 0) >= 90


def format_pager_alert_message(story: Dict[str, Any], user_id: int) -> str:
    """Formats an institutional private DM pager alert when thresholds are breached."""
    title = story.get("title", "High-Signal Event")
    summary = story.get("summary", "")
    score = story.get("virality_score", 0)
    cat = (story.get("category") or "TECH INTELLIGENCE").upper()
    link = story.get("link") or story.get("primary_url") or ""
    metrics = story.get("metrics", [])
    if isinstance(metrics, str):
        try:
            metrics = json.loads(metrics)
        except Exception:
            metrics = [metrics]

    clean_m = " • ".join([str(m) for m in metrics[:3]]) if metrics else ""

    msg = (
        f"<b>[EXTROVERTNERD BESPOKE SIGNAL PAGER ALERT]</b>\n"
        f"Channel: <code>{html.escape(cat)}</code> | Signal: <code>{score}/100</code>\n"
        f"Subscriber: <code>{user_id}</code> | Urgency: <b>THRESHOLD BREACHED</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"<b>{html.escape(title)}</b>\n\n"
        f"<b>30-SEC BRIEFING:</b>\n{html.escape(summary)}\n\n"
    )
    if clean_m:
        msg += f"<b>KEY METRICS:</b> <code>{html.escape(clean_m)}</code>\n\n"

    msg += (
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<i>Private Institutional Pager Delivery</i>"
    )
    return msg


def build_pager_alert_keyboard(story: Dict[str, Any]) -> Dict[str, Any]:
    """Generates 1-tap deep interrogation and dossier action buttons for pager alerts."""
    sid = str(story.get("id")) if story.get("id") else str(abs(hash(story.get("title", ""))))[:12]
    buttons = [
        [
            {"text": "[Interrogate Q&A (/ask)]", "url": f"https://t.me/extrovertNerd_news_bot?start=ask_{sid}"},
            {"text": "[Executive PDF Dossier]", "url": f"https://t.me/extrovertNerd_news_bot?start=pdf_{sid}"}
        ],
        [
            {"text": "[Configure Pager Filters]", "url": "https://t.me/extrovertNerd_news_bot?start=pager"}
        ]
    ]
    return {"inline_keyboard": buttons}


def notify_pager_subscribers(story: Dict[str, Any]) -> int:
    """
    Evaluates breached thresholds against all active Pro/VIP subscribers.
    Dispatches instant private DM alerts and records deduplication.
    Returns count of subscribers paged.
    """
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT f.user_id 
        FROM user_pager_filters f
        JOIN user_subscriptions s ON f.user_id = s.user_id
        WHERE f.pager_active = 1 
          AND s.tier IN ('pro', 'vip', 'enterprise')
          AND s.status = 'active'
    """)
    active_users = [row[0] for row in cur.fetchall()]
    conn.close()

    if not active_users:
        return 0

    # Lazy import to avoid circular dependency
    from platforms.telegram_pro.dispatcher import send_telegram_alert, get_stable_story_id

    sid = get_stable_story_id(story)
    notified_count = 0

    for uid in active_users:
        if story_matches_pager_filters(story, uid) or story_matches_watchlist(story, uid):
            conn = get_db_connection()
            try:
                now_str = time.strftime("%Y-%m-%d %H:%M:%S")
                cur = conn.execute(
                    "INSERT OR IGNORE INTO pager_dispatches (user_id, story_id, paged_at) VALUES (?, ?, ?)",
                    (uid, sid, now_str),
                )
                conn.commit()
                claimed = (cur.rowcount or 0) == 1
            finally:
                conn.close()

            if not claimed:
                continue

            alert_text = format_pager_alert_message(story, uid)
            kb = build_pager_alert_keyboard(story)
            img_path = story.get("image_path")
            success = send_telegram_alert(str(uid), alert_text, image_path=img_path, reply_markup=kb)
            if success:
                notified_count += 1
            else:
                conn = get_db_connection()
                try:
                    conn.execute("DELETE FROM pager_dispatches WHERE user_id = ? AND story_id = ?", (uid, sid))
                    conn.commit()
                finally:
                    conn.close()

    return notified_count

