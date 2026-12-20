"""
ExtrovertNerd Enterprise Telegram Intelligence Bot Service
Next-Generation News Briefing & Intelligence Sharing Engine:
 - Multi-Perspective Briefing Switcher ([30s Scan] |  Deep Teardown | [Market & VC] Impact)
 - Studio-Grade AI Audio Narration & Voice Briefings (/voice, /podcast)
 - Dark-Mode 1200x675 Visual Intelligence Social Cards (/card)
 - Omni-Platform 1-Tap Share Sheet (Telegram, Twitter/X, LinkedIn, WhatsApp, Markdown)
 - Live Community Reaction & Consensus Polling ([Signal] | [Innovation] | [Overhype]d)
 - Daily Morning Pulse & Evening Wrap Front-Page Editions (/morning_pulse, /evening_wrap)
 - Interactive Paginated Card Deck Reader (/top)
 - Direct B2B Institutional PDF Dossier Delivery (/pdf)
 - Saved Bookmarks & Reading List (/saved, /bookmarks)
 - Natural Language Full-Text Search (/search <query>)
 - Deep-Dive Story Breakdowns (/start story_<id> & /start audio_<id>)
 - Inline Search Query Sharing (@extrovertNerd_news_bot <keyword>)
 - Personalized Alert Preferences (/alerts toggle buttons)
 - Native Telegram Stars Checkout (/vip)
 - Support Inquiry Routing to VIP Admin (/support <message>)
 - Admin Channel Broadcast Command (/broadcast <channel|all> <message>)
 - Real-Time System Health & Stats (/stats)
"""

import os
import sys
import time
import html
import json
import sqlite3
import urllib.parse
import requests
from typing import Dict, Any, List, Optional
from dotenv import load_dotenv

# Ensure environment is loaded
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


def get_bot_token() -> str:
    """Returns active Telegram bot token dynamically from environment."""
    return (
        os.getenv("TELEGRAM_BOT_TOKEN")
        or os.getenv("TELEGRAM_PRO_BOT_TOKEN")
        or os.getenv("ELEGRAM_BOT_TOKEN")
        or ""
    ).strip()


def get_api_base() -> str:
    """Returns active Telegram API endpoint dynamically."""
    return f"https://api.telegram.org/bot{get_bot_token()}"


TELEGRAM_BOT_TOKEN = get_bot_token()
TELEGRAM_ADMIN_CHAT_ID = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
API_BASE = get_api_base()

BOT_RUNTIME_STATE: Dict[str, Any] = {
    "is_running": False,
    "last_poll_ts": None,
    "last_update_id": None,
    "updates_processed": 0,
    "last_error": None
}


def get_bot_runtime_state() -> Dict[str, Any]:
    """Returns telemetry on the running bot service."""
    return dict(BOT_RUNTIME_STATE)

# Import database & intelligence engines
from config import DATA_DIR
from vault import get_db_connection, list_recent_arcs, get_vault_stats, get_story_arc, search_stories_fts
from velocity import compute_trend_velocity
from platforms.telegram_pro.config import NICHE_CATALOG
from platforms.telegram_pro.audio_narrator import (
    synthesize_story_audio,
    synthesize_daily_briefing_audio,
    send_telegram_audio,
    send_telegram_voice
)
from platforms.telegram_pro.visual_card import generate_briefing_card
from platforms.telegram_pro.share_sheet import build_share_payloads, build_share_sheet_keyboard
from analysis_engine import (
    generate_day_analysis,
    generate_month_analysis,
    build_analysis_response_keyboard,
    normalize_genre
)
from platforms.telegram_pro.ascii_diagrams import get_ascii_diagram_for_channel
from platforms.telegram_pro.perspective_engine import (
    format_perspective_post,
    build_perspective_keyboard,
    PERSPECTIVE_LABELS
)
from platforms.telegram_pro.saga_stepper import (
    format_saga_chapter_post,
    build_saga_keyboard
)
from platforms.telegram_pro.conviction_engine import (
    cast_conviction_vote,
    get_conviction_stats
)
from platforms.telegram_pro.interrogate_engine import (
    format_interrogation_menu,
    answer_interrogation_vector,
    build_interrogation_keyboard,
    get_story_by_id
)
from platforms.telegram_pro.pdf_dossier_generator import generate_story_pdf_dossier
from platforms.telegram_pro.threshold_pager import (
    format_pager_menu,
    build_pager_keyboard,
    toggle_pager_filter,
    get_user_pager_filters,
    story_matches_pager_filters,
    add_watch_keyword,
    remove_watch_keyword,
    list_watch_keywords
)
from platforms.telegram_pro.subscription_engine import (
    get_user_subscription,
    set_user_subscription,
    increment_user_query_count,
    check_feature_access,
    format_paywall_card,
    build_paywall_keyboard,
    link_telegram_to_email,
    FREE_DAILY_QUERY_LIMIT
)
from platforms.telegram_pro.terminal_features import (
    set_user_role,
    get_user_role,
    format_role_takeaway,
    format_contrarian_radar,
    format_weekly_recap,
    format_cross_story_brief_tg,
    format_entity_battlecard_tg,
    format_team_brief,
    build_personalized_briefing_stories,
    format_personalized_briefing_text
)


_BOT_INIT_DB_PATH: Optional[str] = None


def init_bot_db():
    """Initializes user notification preferences, bookmarks, and reactions tables in tech vault."""
    global _BOT_INIT_DB_PATH
    import vault as _v
    cur_db = _v.DB_PATH
    if _BOT_INIT_DB_PATH == cur_db and os.path.exists(cur_db):
        return
    _v.init_vault()
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
        CREATE TABLE IF NOT EXISTS user_alert_prefs (
            user_id INTEGER PRIMARY KEY,
            ai INTEGER DEFAULT 1,
            cve INTEGER DEFAULT 1,
            funding INTEGER DEFAULT 1,
            space INTEGER DEFAULT 1,
            updated_at TEXT
        );
        """)
        cur.execute("""
        CREATE TABLE IF NOT EXISTS user_bookmarks (
            user_id INTEGER,
            story_id TEXT,
            title TEXT,
            link TEXT,
            saved_at TEXT,
            PRIMARY KEY (user_id, story_id)
        );
        """)
        cur.execute("""
        CREATE TABLE IF NOT EXISTS story_reactions (
            story_id TEXT,
            user_id INTEGER,
            reaction_type TEXT,
            created_at TEXT,
            PRIMARY KEY (story_id, user_id, reaction_type)
        );
        """)
        conn.commit()
        _BOT_INIT_DB_PATH = cur_db
    finally:
        conn.close()


def send_tg_message(chat_id: Any, text: str, reply_markup: Dict = None) -> bool:
    """Sends HTML formatted message to Telegram user or channel."""
    token = get_bot_token()
    if not token:
        return False
    url = f"{get_api_base()}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup
    try:
        r = requests.post(url, json=payload, timeout=10)
        return r.status_code == 200
    except Exception as e:
        print(f"[-] Send message error ({chat_id}): {e}")
        return False


def send_tg_photo(chat_id: Any, photo_path: str, caption: str = "", reply_markup: Dict = None) -> bool:
    """Sends a photo with HTML caption to Telegram."""
    token = get_bot_token()
    if not token or not os.path.exists(photo_path):
        return False
    url = f"{get_api_base()}/sendPhoto"
    data_payload = {
        "chat_id": chat_id,
        "caption": caption[:1020],
        "parse_mode": "HTML"
    }
    if reply_markup:
        data_payload["reply_markup"] = json.dumps(reply_markup)
    try:
        with open(photo_path, "rb") as f:
            r = requests.post(url, data=data_payload, files={"photo": f}, timeout=15)
        return r.status_code == 200
    except Exception as e:
        print(f"[-] Send photo error ({chat_id}): {e}")
        return False


def send_tg_document(chat_id: Any, doc_path: str, caption: str = "", reply_markup: Optional[Dict[str, Any]] = None) -> bool:
    """Sends a PDF or file document with HTML caption and optional inline keyboard to Telegram."""
    token = get_bot_token()
    if not token or not os.path.exists(doc_path):
        return False
    url = f"{get_api_base()}/sendDocument"
    try:
        data_payload = {"chat_id": chat_id, "caption": caption[:1020], "parse_mode": "HTML"}
        if reply_markup:
            data_payload["reply_markup"] = json.dumps(reply_markup)
        with open(doc_path, "rb") as f:
            r = requests.post(
                url,
                data=data_payload,
                files={"document": f},
                timeout=25
            )
        return r.status_code == 200
    except Exception as e:
        print(f"[-] Send doc error ({chat_id}): {e}")
        return False


def edit_tg_message(chat_id: Any, message_id: int, text: str, reply_markup: Dict = None) -> bool:
    """Edits an existing Telegram message in place for smooth pagination."""
    token = get_bot_token()
    if not token:
        return False
    url = f"{get_api_base()}/editMessageText"
    payload = {
        "chat_id": chat_id,
        "message_id": message_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup
    try:
        r = requests.post(url, json=payload, timeout=8)
        return r.status_code == 200
    except Exception as e:
        print(f"[-] Edit message error: {e}")
        return False


def answer_callback_query(callback_query_id: str, text: str = "", show_alert: bool = False):
    """Dismisses Telegram's loading spinner on button click."""
    token = get_bot_token()
    if not token:
        return
    url = f"{get_api_base()}/answerCallbackQuery"
    try:
        requests.post(
            url,
            json={"callback_query_id": callback_query_id, "text": text, "show_alert": show_alert},
            timeout=5
        )
    except Exception:
        pass


def get_back_button(target: str = "menu_main", include_deck: bool = True) -> Dict[str, Any]:
    """Generates back button with optional 1-tap deck navigation."""
    if include_deck and target == "menu_main":
        return {
            "inline_keyboard": [
                [
                    {"text": "[Top Stories Deck]", "callback_data": "page_top_0_scan"},
                    {"text": "[Back to Main Menu]", "callback_data": target}
                ]
            ]
        }
    return {"inline_keyboard": [[{"text": "[Back to Main Menu]", "callback_data": target}]]}


def get_main_menu_keyboard() -> Dict[str, Any]:
    """Builds clean 6-button interactive inline keyboard for ExtrovertNerd bot."""
    return {
        "inline_keyboard": [
            [
                {"text": "[Today's Pulse]", "callback_data": "menu_briefing"},
                {"text": "[Top Stories]", "callback_data": "page_top_0_scan"}
            ],
            [
                {"text": "[Story Arcs]", "callback_data": "menu_arcs"},
                {"text": "[Funding & CVEs]", "callback_data": "menu_funding"}
            ],
            [
                {"text": "[Alerts & Watchlist]", "callback_data": "menu_alerts"},
                {"text": "[All Channels]", "callback_data": "menu_channels"}
            ]
        ]
    }


def get_channels_menu_keyboard() -> Dict[str, Any]:
    """Generates keyboard buttons representing each specialized channel with join links & on-demand analysis."""
    buttons = [
        [
            {"text": "[VC Deal Digest]", "callback_data": "anl_startups_venture_day"},
            {"text": "[AI Model Report]", "callback_data": "anl_ai_research_day"}
        ],
        [
            {"text": "[Zero-Day Threat Matrix]", "callback_data": "anl_cyber_security_day"},
            {"text": "[Dev & Cloud Radar]", "callback_data": "anl_dev_infra_day"}
        ],
        [
            {"text": "[Space & Quantum Log]", "callback_data": "anl_deeptech_space_day"},
            {"text": "[VIP Master Digest]", "callback_data": "anl_all_access_day"}
        ]
    ]
    for key, spec in NICHE_CATALOG.items():
        buttons.append([{"text": f"[{spec.get('title', key)}]", "callback_data": f"chan_{key}"}])
    buttons.append([{"text": "[Back to Main Menu]", "callback_data": "menu_main"}])
    return {"inline_keyboard": buttons}


# Aliases for test suites
build_main_menu = get_main_menu_keyboard
build_channels_menu = get_channels_menu_keyboard


def get_story_reactions(story_id_prefix: str) -> Dict[str, int]:
    """Returns reaction counts for a story."""
    init_bot_db()
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT reaction_type, COUNT(*) FROM story_reactions
        WHERE story_id LIKE ? GROUP BY reaction_type
    """, (f"%{story_id_prefix}%",))
    rows = cur.fetchall()
    conn.close()
    counts = {"fire": 0, "bulb": 0, "hype": 0}
    for r in rows:
        counts[r[0]] = r[1]
    return counts


def toggle_story_reaction(story_id_prefix: str, user_id: int, rx_type: str) -> (bool, Dict[str, int]):
    """Toggles a user's reaction for a story and returns updated counts."""
    init_bot_db()
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT id FROM stories WHERE id LIKE ? LIMIT 1", (f"%{story_id_prefix}%",))
    row = cur.fetchone()
    full_sid = str(row[0]) if row else story_id_prefix

    cur.execute("SELECT 1 FROM story_reactions WHERE story_id = ? AND user_id = ? AND reaction_type = ?", (full_sid, user_id, rx_type))
    exists = cur.fetchone()
    if exists:
        cur.execute("DELETE FROM story_reactions WHERE story_id = ? AND user_id = ? AND reaction_type = ?", (full_sid, user_id, rx_type))
        added = False
    else:
        cur.execute("""
            INSERT INTO story_reactions (story_id, user_id, reaction_type, created_at)
            VALUES (?, ?, ?, ?)
        """, (full_sid, user_id, rx_type, time.strftime("%Y-%m-%d %H:%M:%S")))
        added = True
    conn.commit()
    conn.close()
    return added, get_story_reactions(full_sid)


def handle_on_demand_analysis(
    chat_id: Any,
    genre: str,
    timeframe: str = "day",
    date_target: Optional[str] = None,
    message_id: Optional[int] = None
):
    """Generates and delivers tailored Day or 30-Day Month Sector Analysis with interactive controls."""
    if timeframe == "month":
        report_text = generate_month_analysis(genre, target_month=date_target)
    else:
        report_text = generate_day_analysis(genre, target_date=date_target)

    kb = build_analysis_response_keyboard(genre, timeframe=timeframe)
    if message_id:
        edit_tg_message(chat_id, message_id, report_text, reply_markup=kb)
    else:
        send_tg_message(chat_id, report_text, reply_markup=kb)


def handle_start(chat_id: Any, user_first_name: str, payload_arg: str = ""):
    """Sends the welcome terminal card or routes deep links."""
    if payload_arg:
        p_arg = payload_arg.strip()
        if p_arg == "deck":
            handle_paged_top(chat_id, page=0, perspective="scan")
            return
        elif p_arg in ("upgrade", "vip", "pro"):
            paywall_text = format_paywall_card("ExtrovertNerd Pro Intelligence Membership", chat_id)
            send_tg_message(chat_id, paywall_text, reply_markup=build_paywall_keyboard(chat_id))
            return
        elif p_arg in ("today", "pulse", "briefing", "morning_pulse"):
            handle_daily_briefing(chat_id)
            return
        elif p_arg in ("podcast", "voice"):
            handle_voice_podcast(chat_id)
            return
        elif p_arg in ("channels", "catalog"):
            handle_channels_directory(chat_id)
            return
        elif p_arg.startswith("link_") or p_arg.startswith("sync_"):
            code = p_arg.split("_", 1)[1].strip()
            msg = (
                f"<b>[WEB ACCOUNT SYNC CODE: <code>{html.escape(code)}</code>]</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"To bind your Telegram terminal with your web subscription, reply with:\n\n"
                f"<code>/link_email your@email.com {html.escape(code)}</code>"
            )
            send_tg_message(chat_id, msg, reply_markup=get_back_button())
            return
        elif p_arg.startswith("story_"):
            story_token = p_arg[6:].strip()
            handle_story_deep_dive(chat_id, story_token)
            return
        elif p_arg.startswith("audio_"):
            story_token = p_arg[6:].strip()
            handle_audio_briefing(chat_id, story_token)
            return
        elif p_arg.startswith("req_day_"):
            parts = p_arg[8:].split("_")
            genre = parts[0]
            date_code = parts[1] if len(parts) > 1 else ""
            handle_on_demand_analysis(chat_id, genre, timeframe="day", date_target=date_code)
            return
        elif p_arg.startswith("req_month_"):
            parts = p_arg[10:].split("_")
            genre = parts[0]
            date_code = parts[1] if len(parts) > 1 else ""
            access = check_feature_access(chat_id, "month_analysis")
            if not access["granted"]:
                paywall_text = format_paywall_card("30-Day Macro Sector & VC Flow Analysis", chat_id)
                send_tg_message(chat_id, paywall_text, reply_markup=build_paywall_keyboard(chat_id))
                return
            handle_on_demand_analysis(chat_id, genre, timeframe="month", date_target=date_code)
            return
        elif p_arg.startswith("ask_"):
            story_token = p_arg[4:].strip()
            story_obj = get_story_by_id(story_token)
            if not story_obj:
                # Fallback to latest top story if ID wasn't found
                conn = get_db_connection()
                row = conn.execute("SELECT * FROM stories ORDER BY harvested_at DESC, virality_score DESC LIMIT 1").fetchone()
                conn.close()
                story_obj = dict(row) if row else None
            if story_obj:
                menu_text = format_interrogation_menu(story_obj)
                send_tg_message(chat_id, menu_text, reply_markup=build_interrogation_keyboard(str(story_obj.get("id", story_token))))
            else:
                send_tg_message(chat_id, "<b>[INTERROGATION]</b> No stories available in vault yet. Try <code>/top</code>.")
            return
        elif p_arg.startswith("pdf_"):
            story_token = p_arg[4:].strip()
            handle_story_pdf_delivery(chat_id, story_token)
            return
        elif p_arg.startswith("saga_"):
            story_token = p_arg[5:].strip()
            saga_text = format_saga_chapter_post(story_token, chapter_idx=0)
            send_tg_message(chat_id, saga_text, reply_markup=build_saga_keyboard(story_token, chapter_idx=0))
            return
        elif p_arg.startswith("persp_"):
            story_token = p_arg[6:].strip()
            story_obj = get_story_by_id(story_token)
            if story_obj:
                p_text = format_perspective_post(story_obj, perspective="executive_30s")
                send_tg_message(chat_id, p_text, reply_markup=build_perspective_keyboard(story_obj, current_perspective="executive_30s"))
            return
        elif p_arg == "pager" or p_arg.startswith("pgr"):
            access = check_feature_access(chat_id, "pager")
            if not access["granted"]:
                paywall_text = format_paywall_card("Bespoke Signal Pager", chat_id)
                send_tg_message(chat_id, paywall_text, reply_markup=build_paywall_keyboard(chat_id))
            else:
                p_menu = format_pager_menu(chat_id)
                send_tg_message(chat_id, p_menu, reply_markup=build_pager_keyboard(chat_id))
            return

    # Default fallback when payload_arg is empty (standard /start command)
    stats = get_vault_stats()
    clean_user = html.escape(user_first_name or "Nerd")
    welcome_text = (
        f"<b>[EXTROVERTNERD TECH INTELLIGENCE TERMINAL]</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"Welcome, <b>{clean_user}</b>.\n\n"
        f"Autonomous institutional tech intelligence terminal indexing "
        f"<b>{stats.get('total_stories', 0)} verified milestones</b> across "
        f"foundation AI, cybersecurity zero-days, silicon compute, and venture capital.\n\n"
        f"<i>Select an intelligence stream or institutional tool below:</i>"
    )
    send_tg_message(chat_id, welcome_text, reply_markup=get_main_menu_keyboard())


def handle_story_pdf_delivery(chat_id: Any, story_token: str):
    """Compiles and delivers a 2-page dark/light executive memorandum for a story."""
    access = check_feature_access(chat_id, "pdf")
    if not access["granted"]:
        paywall_text = format_paywall_card("Executive PDF Dossier", chat_id)
        send_tg_message(chat_id, paywall_text, reply_markup=build_paywall_keyboard(chat_id))
        return

    send_tg_message(chat_id, "<b>[COMPILING EXECUTIVE PDF MEMORANDUM]</b>\n<i>Synthesizing verified telemetry, benchmarks, and audit signature...</i>")
    try:
        pdf_path = generate_story_pdf_dossier(story_token)
        if pdf_path and os.path.exists(pdf_path):
            caption = (
                "<b>[EXTROVERTNERD EXECUTIVE INTELLIGENCE MEMORANDUM]</b>\n"
                f"Reference ID: EN-{story_token[:12].upper()}\n"
                "Proprietary B2B Dossier compiled autonomously by ExtrovertNerd Research Engine."
            )
            nav_kb = {
                "inline_keyboard": [
                    [
                        {"text": "[Top Stories Deck]", "callback_data": "page_top_0_scan"},
                        {"text": "[Interrogate Q&A]", "callback_data": f"deep_{story_token[:12]}"}
                    ],
                    [
                        {"text": "[Back to Main Menu]", "callback_data": "menu_main"}
                    ]
                ]
            }
            send_tg_document(chat_id, pdf_path, caption=caption, reply_markup=nav_kb)
            return
        else:
            send_tg_message(chat_id, "[-] Error: Failed to compile story PDF memorandum.", reply_markup=get_back_button())
    except Exception as e:
        send_tg_message(chat_id, f"[-] Error generating PDF dossier: {e}", reply_markup=get_back_button())


def render_briefing_perspective(story: Dict[str, Any], perspective: str = "scan") -> str:
    """
    Renders structured news briefing from three specialized vantage points:
     - 'scan':  30-Second Executive Scan (TL;DR bullets + metrics)
     - 'deep':  Technical Architecture & Deep Teardown
     - 'mkt':   Market, VC Valuations & Competitive Impact
    """
    from morning_pulse_engine import get_clean_publisher_name
    title = html.escape(story.get("title", ""))
    cat = story.get("sector_label") or story.get("category", "Technology")
    score = story.get("virality_score", 95)
    from platforms.telegram_pro.config import safe_tg_href
    link = story.get("link") or ""
    publisher = get_clean_publisher_name(story.get("source", ""), link)
    safe_lnk = safe_tg_href(link)
    source = f"<a href='{safe_lnk}'>{html.escape(publisher)}</a>" if safe_lnk else html.escape(publisher)
    summary = story.get("summary", "")
    why = story.get("why_it_matters", "")

    # Parse key developments
    key_devs = story.get("key_developments", [])
    if isinstance(key_devs, str):
        try:
            key_devs = json.loads(key_devs)
        except Exception:
            key_devs = []

    # Parse metrics
    metrics = story.get("metrics")
    if isinstance(metrics, str):
        try:
            metrics = json.loads(metrics)
        except Exception:
            metrics = [metrics]

    # Parse quotes
    quotes = story.get("key_quotes")
    if isinstance(quotes, str):
        try:
            quotes = json.loads(quotes)
        except Exception:
            quotes = [quotes]

    # Parse executive impact
    exec_impact = story.get("executive_impact")
    if isinstance(exec_impact, str):
        try:
            exec_impact = json.loads(exec_impact)
        except Exception:
            exec_impact = {}

    if perspective == "deep":
        msg = f"<b>TECHNICAL TEARDOWN & DEEP ARCHITECTURE</b>\n"
        msg += f"━━━━━━━━━━━━━━━━━━━━━━\n"
        msg += f"<b>{title}</b>\n"
        msg += f"<i>{cat} | Signal: {score}/100 | {source}</i>\n\n"

        if key_devs and isinstance(key_devs, list):
            msg += "<b>KEY DEVELOPMENTS:</b>\n"
            for d in key_devs[:3]:
                msg += f"• {html.escape(str(d))}\n"
            msg += "\n"
        elif summary:
            msg += f"<b>TECHNICAL SUMMARY:</b>\n{html.escape(summary)}\n\n"

        if metrics:
            clean_m = [f"<code>{html.escape(str(m))}</code>" for m in metrics[:4]]
            msg += f"<b>EXTRACTED METRICS:</b> {' • '.join(clean_m)}\n\n"

        if quotes and len(quotes) > 0:
            msg += f"<b>EXECUTIVE VOICE:</b>\n<i>\"{html.escape(str(quotes[0]))}\"</i>\n\n"

        if isinstance(exec_impact, dict) and exec_impact.get("developer_engineer"):
            msg += f"<b>ENGINEERING TAKEAWAY:</b>\n{html.escape(str(exec_impact['developer_engineer']))}\n\n"
        elif why:
            msg += f"<b>STRATEGIC IMPACT:</b>\n{html.escape(why)}\n\n"

        # Story saga tracker
        arc_timeline = story.get("arc_timeline")
        if isinstance(arc_timeline, str):
            try:
                arc_timeline = json.loads(arc_timeline)
            except Exception:
                arc_timeline = []
        if arc_timeline and len(arc_timeline) > 1:
            msg += f"<b>STORY SAGA:</b> Chapter {len(arc_timeline)} of ongoing narrative\n\n"

    elif perspective == "mkt":
        msg = f"<b>MARKET, VC VALUATIONS & COMPETITIVE IMPACT</b>\n"
        msg += f"━━━━━━━━━━━━━━━━━━━━━━\n"
        msg += f"<b>{title}</b>\n"
        msg += f"<i>{cat} | Signal: {score}/100 | {source}</i>\n\n"

        if metrics:
            clean_m = [f"<code>{html.escape(str(m))}</code>" for m in metrics[:4]]
            msg += f"<b>DEAL & RUN-RATE SIGNALS:</b>\n{' • '.join(clean_m)}\n\n"

        if isinstance(exec_impact, dict) and exec_impact.get("business_investor"):
            msg += f"<b>INVESTOR / VC PERSPECTIVE:</b>\n{html.escape(str(exec_impact['business_investor']))}\n\n"
        elif why:
            msg += f"<b>MARKET SIGNIFICANCE:</b>\n{html.escape(why)}\n\n"

        msg += (
            "<b>COMPETITIVE IMPLICATIONS:</b>\n"
            "• Accelerates enterprise migration towards modern primitives.\n"
            "• Puts pricing pressure on legacy incumbent solutions.\n\n"
        )

    else:  # Default: 'scan' (30-Sec Executive Briefing)
        msg = f"<b>EXECUTIVE 30-SEC BRIEFING</b>\n"
        msg += f"━━━━━━━━━━━━━━━━━━━━━━\n"
        msg += f"<b>{title}</b>\n"
        msg += f"<i>{cat} | Signal: {score}/100 | {source}</i>\n\n"

        if summary:
            msg += f"<b>TAKEAWAYS:</b>\n{html.escape(summary)}\n\n"

        if metrics:
            clean_m = [f"<code>{html.escape(str(m))}</code>" for m in metrics[:4]]
            msg += f"<b>KEY METRICS:</b> {' • '.join(clean_m)}\n\n"

        if why:
            msg += f"<b>WHY IT MATTERS:</b>\n{html.escape(why)}\n\n"

    msg += f"━━━━━━━━━━━━━━━━━━━━━━\n"
    if safe_lnk:
        msg += f"<a href='{safe_lnk}'>Read Direct Wire Source</a>\n"
    msg += "<i>ExtrovertNerd Tech Intelligence</i>"
    return msg


def handle_paged_top(
    chat_id: Any,
    page: int = 0,
    perspective: str = "scan",
    message_id: Optional[int] = None
):
    """
    Renders an interactive multi-perspective paginated briefing reader.
    Allows users to flip through top stories like a mobile slide deck and switch vantage points in-place.
    """
    from morning_pulse_engine import get_balanced_pulse_stories
    rows = get_balanced_pulse_stories(limit=5)

    if not rows:
        send_tg_message(chat_id, "No stories currently in vault.", reply_markup=get_back_button())
        return

    total = len(rows)
    page = max(0, min(page, total - 1))
    r = dict(rows[page])
    sid = str(r["id"])

    # Render body according to perspective + user role lens
    msg_body = render_briefing_perspective(r, perspective=perspective)
    role_block = ""
    try:
        u_role = get_user_role(int(chat_id))
        if u_role and u_role != "general":
            role_block = f"\n\n<b>{html.escape(format_role_takeaway(r, u_role))}</b>"
    except Exception:
        pass
    header_line = f"<b>STORY [{page + 1} / {total}]</b> | <i>Perspective: {perspective.upper()}</i>\n\n"
    full_msg = header_line + msg_body + role_block

    # Navigation indices
    prev_idx = page - 1 if page > 0 else total - 1
    next_idx = page + 1 if page < total - 1 else 0

    # Get reaction counters
    rx = get_story_reactions(sid[:12])

    # Perspective switcher buttons (highlight active)
    def p_btn(p_key, label):
        is_active = (p_key == perspective)
        tag = f"• {label} •" if is_active else label
        return {"text": tag, "callback_data": f"page_top_{page}_{p_key}"}

    # Clean Executive Navigation Keyboard (3 rows, zero clutter)
    nav_keyboard = {
        "inline_keyboard": [
            # Row 1: Perspective Switcher
            [
                p_btn("scan", "[30s Scan]"),
                p_btn("deep", "[Deep Dive]"),
                p_btn("mkt", "[Market & VC]")
            ],
            # Row 2: Flip Deck Navigation
            [
                {"text": "[< Prev]", "callback_data": f"page_top_{prev_idx}_{perspective}"},
                {"text": f"[{page + 1} of {total}]", "callback_data": "noop"},
                {"text": "[Next >]", "callback_data": f"page_top_{next_idx}_{perspective}"}
            ],
            # Row 3: Audio & Executive Hub
            [
                {"text": "[Listen Audio]", "callback_data": f"play_audio_{sid[:12]}"},
                {"text": "[Morning Pulse]", "callback_data": "menu_briefing"},
                {"text": "[Main Menu]", "callback_data": "menu_main"}
            ]
        ]
    }

    if message_id:
        edit_tg_message(chat_id, message_id, full_msg, reply_markup=nav_keyboard)
    else:
        send_tg_message(chat_id, full_msg, reply_markup=nav_keyboard)


def handle_top10(chat_id: Any):
    """Wrapper for top deck reader."""
    handle_paged_top(chat_id, page=0, perspective="scan")


def handle_daily_briefing(chat_id: Any):
    """Renders the executive morning round-up digest with 5 balanced sectors and minimal de-cluttered buttons."""
    from morning_pulse_engine import get_balanced_pulse_stories, get_clean_publisher_name
    rows = get_balanced_pulse_stories(limit=5)

    date_str = time.strftime("%A, %d %B %Y", time.gmtime())
    msg = (
        f"<b>[EXTROVERTNERD MORNING PULSE]</b>\n"
        f"<i>{date_str} | Morning Executive Briefing</i>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<i>5 Core Verticals. 5 Verified Breakthroughs. Zero Noise.</i>\n\n"
    )

    num_tags = ["[01]", "[02]", "[03]", "[04]", "[05]"]
    u_role = "general"
    try:
        u_role = get_user_role(int(chat_id))
    except Exception:
        u_role = "general"

    for idx, r in enumerate(rows):
        tag = num_tags[idx] if idx < len(num_tags) else f"[{idx+1:02d}]"
        sector_label = r.get("sector_label") or r.get("category", "Technology")
        title = html.escape(r["title"])
        score = r["virality_score"]
        from platforms.telegram_pro.config import safe_tg_href
        link = r.get("link") or ""
        publisher = get_clean_publisher_name(r.get("source", ""), link)
        safe_lnk = safe_tg_href(link)
        source_anchor = f"<a href='{safe_lnk}'>{html.escape(publisher)}</a>" if safe_lnk else html.escape(publisher)

        msg += f"<b>{tag} [{html.escape(str(sector_label).upper())}]</b>\n"
        msg += f"<b>{title}</b>\n"
        if r.get("summary"):
            clean_summary = r["summary"].rstrip(" .…")
            msg += f"   └ <i>{html.escape(clean_summary)}</i>\n"

        if r.get("metrics"):
            try:
                m_list = json.loads(r["metrics"]) if isinstance(r["metrics"], str) else r["metrics"]
                if m_list:
                    clean_m = [f"<code>{html.escape(str(m))}</code>" for m in m_list[:3]]
                    msg += f"   [Metrics: {' • '.join(clean_m)}]\n"
            except Exception:
                pass

        if u_role and u_role != "general":
            msg += f"   <i>Role Takeaway: {html.escape(format_role_takeaway(dict(r), u_role)[:140])}</i>\n"

        msg += f"   <i>Signal: {score}/100 | Source: {source_anchor}</i>\n\n"

    msg += (
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "<i>[Executive Actions] Read stories in the interactive deck or listen to the 60s podcast below:</i>"
    )

    clean_keyboard = {
        "inline_keyboard": [
            [
                {"text": "[Read Stories Deck]", "callback_data": "page_top_0_scan"},
                {"text": "[Listen Podcast (60s)]", "callback_data": "menu_podcast"}
            ],
            [
                {"text": "[Download PDF Dossier]", "callback_data": "download_pdf"},
                {"text": "[Main Menu]", "callback_data": "menu_main"}
            ]
        ]
    }

    send_tg_message(chat_id, msg, reply_markup=clean_keyboard)


def handle_audio_briefing(chat_id: Any, story_token: str):
    """Synthesizes and sends 30-45s spoken audio voice note for a story."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM stories WHERE id LIKE ? OR title LIKE ? LIMIT 1", (f"%{story_token}%", f"%{story_token}%"))
    row = cur.fetchone()
    conn.close()

    if not row:
        send_tg_message(chat_id, "Story not found for audio narration.", reply_markup=get_back_button())
        return

    story = dict(row)
    send_tg_message(chat_id, "<i>Synthesizing studio-grade executive voice briefing...</i>")

    mp3_path = synthesize_story_audio(story)
    if not mp3_path or not os.path.exists(mp3_path):
        send_tg_message(chat_id, "Audio synthesizer is currently busy or offline. Please try again shortly.", reply_markup=get_back_button())
        return

    caption = (
        f"<b>EXTROVERTNERD AUDIO BRIEFING</b>\n\n"
        f"<b>{html.escape(story.get('title', ''))}</b>\n\n"
        f"<i>Signal: {story.get('virality_score', 95)}/100 | {html.escape(str(story.get('category', 'Tech')))}</i>\n"
        f"<i>ExtrovertNerd Audio Intelligence</i>"
    )

    audio_kb = {
        "inline_keyboard": [
            [
                {"text": "[Top Stories Deck]", "callback_data": "page_top_0_scan"},
                {"text": "[Deep Dive Dossier]", "callback_data": f"deep_{str(story.get('id', ''))[:12]}"}
            ],
            [
                {"text": "[Back to Main Menu]", "callback_data": "menu_main"}
            ]
        ]
    }
    send_telegram_audio(
        chat_id=chat_id,
        audio_path=mp3_path,
        caption=caption,
        title=story.get("title", "Executive Briefing")[:40],
        performer="ExtrovertNerd Tech Intelligence",
        reply_markup=audio_kb
    )


def handle_voice_podcast(chat_id: Any):
    """Synthesizes and delivers daily executive podcast for 5 balanced sector stories."""
    from morning_pulse_engine import get_balanced_pulse_stories
    rows = get_balanced_pulse_stories(limit=5)

    if not rows:
        send_tg_message(chat_id, "No stories in vault to compile podcast.", reply_markup=get_back_button())
        return

    send_tg_message(chat_id, "<i>Compiling today's Daily Morning Pulse Podcast (60s)...</i>")

    mp3_path = synthesize_daily_briefing_audio(rows)
    if not mp3_path or not os.path.exists(mp3_path):
        send_tg_message(chat_id, "<b>[SYNTHESIS NOTICE]</b> Audio podcast synthesis temporarily unavailable. Please try again shortly.", reply_markup=get_back_button())
        return

    date_str = time.strftime("%A, %d %b %Y", time.gmtime())
    caption = (
        f"<b>[EXTROVERTNERD MORNING PULSE PODCAST]</b>\n"
        f"<i>{date_str} | 60-Second Audio Intelligence</i>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<i>Executive spoken summary of today's top 5 sector breakthroughs across AI, Cybersecurity, Startups, Cloud, and DeepTech.</i>\n\n"
        f"<i>ExtrovertNerd Audio Intelligence</i>"
    )

    podcast_kb = {
        "inline_keyboard": [
            [
                {"text": "[Read Stories Deck]", "callback_data": "page_top_0_scan"},
                {"text": "[Download PDF Dossier]", "callback_data": "download_pdf"}
            ],
            [
                {"text": "[Main Menu]", "callback_data": "menu_main"}
            ]
        ]
    }
    send_telegram_audio(
        chat_id=chat_id,
        audio_path=mp3_path,
        caption=caption,
        title=f"ExtrovertNerd Morning Pulse ({date_str})",
        performer="ExtrovertNerd Daily Intelligence",
        reply_markup=podcast_kb
    )


def handle_card_preview(chat_id: Any, story_token: str):
    """Generates and delivers dark-mode 1200x675 visual intelligence social card."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM stories WHERE id LIKE ? OR title LIKE ? LIMIT 1", (f"%{story_token}%", f"%{story_token}%"))
    row = cur.fetchone()
    conn.close()

    if not row:
        send_tg_message(chat_id, "Story not found.", reply_markup=get_back_button())
        return

    story = dict(row)
    card_path = generate_briefing_card(story)

    from platforms.telegram_pro.config import safe_tg_href
    safe_wire = safe_tg_href(story.get("link"))
    wire_line = f"<a href='{safe_wire}'>Source Wire</a>" if safe_wire else "Verified Wire"
    caption = (
        f"<b>EXTROVERTNERD VISUAL INTELLIGENCE CARD</b>\n\n"
        f"<b>{html.escape(story.get('title', ''))}</b>\n\n"
        f"<i>Signal: {story.get('virality_score', 95)}/100 | {html.escape(str(story.get('category', 'Tech')))}</i>\n"
        f"{wire_line}"
    )

    kb = {
        "inline_keyboard": [
            [
                {"text": "[Audio Briefing]", "callback_data": f"play_audio_{str(story.get('id', ''))[:12]}"},
                {"text": "[1-Tap Share]", "callback_data": f"menu_share_{str(story.get('id', ''))[:12]}_0"}
            ],
            [
                {"text": "[Back to Deck]", "callback_data": "page_top_0_scan"}
            ]
        ]
    }

    send_tg_photo(chat_id, card_path, caption=caption, reply_markup=kb)


def handle_share_menu(chat_id: Any, story_token: str, return_page: int = 0, message_id: Optional[int] = None):
    """Renders the omni-platform 1-tap share sheet menu for a story."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM stories WHERE id LIKE ? OR title LIKE ? LIMIT 1", (f"%{story_token}%", f"%{story_token}%"))
    row = cur.fetchone()
    conn.close()

    if not row:
        send_tg_message(chat_id, "Story not found.", reply_markup=get_back_button())
        return

    story = dict(row)
    title = html.escape(story.get("title", ""))
    sid = str(story.get("id"))[:12]

    msg = (
        f"<b>OMNI-PLATFORM 1-TAP SHARE SHEET</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>{title}</b>\n\n"
        f"Select a network below to share pre-formatted quotes, metrics, and deep-link access with one tap:"
    )

    kb = build_share_sheet_keyboard(story, back_callback=f"page_top_{return_page}_scan")

    if message_id:
        edit_tg_message(chat_id, message_id, msg, reply_markup=kb)
    else:
        send_tg_message(chat_id, msg, reply_markup=kb)


def handle_copy_markdown(chat_id: Any, story_token: str):
    """Outputs a clean Markdown block ready to copy for Slack, Discord, or Notion."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM stories WHERE id LIKE ? OR title LIKE ? LIMIT 1", (f"%{story_token}%", f"%{story_token}%"))
    row = cur.fetchone()
    conn.close()

    if not row:
        send_tg_message(chat_id, "Story not found.")
        return

    story = dict(row)
    payloads = build_share_payloads(story)

    msg = (
        f"<b>MARKDOWN SNIPPET (Tap to Copy):</b>\n\n"
        f"<code>{html.escape(payloads['markdown_snippet'])}</code>\n\n"
        f"<i>Paste directly into Slack, Discord, Notion, or internal memos.</i>"
    )
    send_tg_message(chat_id, msg, reply_markup=get_back_button())


def handle_bookmark_toggle(user_id: int, story_id_prefix: str) -> bool:
    """Toggles saving a story to the user's bookmarks list."""
    init_bot_db()
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT id, title, link FROM stories WHERE id LIKE ? LIMIT 1", (f"%{story_id_prefix}%",))
    row = cur.fetchone()
    if not row:
        conn.close()
        return False

    sid, title, link = str(row[0]), row[1], row[2]
    cur.execute("SELECT 1 FROM user_bookmarks WHERE user_id = ? AND story_id = ?", (user_id, sid))
    exists = cur.fetchone()

    if exists:
        cur.execute("DELETE FROM user_bookmarks WHERE user_id = ? AND story_id = ?", (user_id, sid))
        conn.commit()
        conn.close()
        return False  # Unsaved
    else:
        cur.execute("""
            INSERT INTO user_bookmarks (user_id, story_id, title, link, saved_at)
            VALUES (?, ?, ?, ?, ?)
        """, (user_id, sid, title, link, time.strftime("%Y-%m-%d %H:%M:%S")))
        conn.commit()
        conn.close()
        return True  # Saved


def handle_saved_bookmarks(chat_id: Any, user_id: int):
    """Displays the user's saved reading list with direct jump buttons."""
    init_bot_db()
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT story_id, title, link, saved_at FROM user_bookmarks
        WHERE user_id = ? ORDER BY saved_at DESC LIMIT 10
    """, (user_id,))
    rows = cur.fetchall()
    conn.close()

    if not rows:
        msg = (
            "<b>SAVED INTELLIGENCE BOOKMARKS</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n\n"
            "Your reading list is currently empty.\n\n"
            "<i>Tip: Tap the <b>[Bookmark]</b> button under any story or channel alert to save it here for later offline review!</i>"
        )
        send_tg_message(chat_id, msg, reply_markup=get_back_button())
        return

    msg = f"<b>YOUR SAVED READING LIST ({len(rows)} Stories)</b>\n━━━━━━━━━━━━━━━━━━━━━━\n\n"
    buttons = []
    for idx, r in enumerate(rows):
        sid = r["story_id"]
        t = html.escape(r["title"])
        msg += f"{idx+1}. <b>{t}</b>\n   <i>Saved: {r['saved_at']}</i>\n\n"
        buttons.append([{"text": f" {t[:34]}...", "callback_data": f"deep_{sid[:12]}"}])

    buttons.append([{"text": "[Back to Main Menu]", "callback_data": "menu_main"}])
    send_tg_message(chat_id, msg, reply_markup={"inline_keyboard": buttons})


def handle_download_pdf(chat_id: Any):
    """Generates and delivers the latest Executive Intelligence PDF dossier directly to the chat."""
    send_tg_message(chat_id, "<i>Compiling institutional B2B Executive Intelligence Dossier...</i>")
    try:
        from report_generator import generate_daily_report
        pdf_path = generate_daily_report()
        if pdf_path and os.path.exists(pdf_path):
            date_str = time.strftime("%Y-%m-%d")
            caption = (
                f"<b>EXTROVERTNERD EXECUTIVE INTELLIGENCE DOSSIER</b>\n"
                f"<i>Edition: {date_str}</i>\n\n"
                f"Complete B2B institutional briefing compiled autonomously by the ExtrovertNerd vault.\n"
                f"<i>ExtrovertNerd Tech Intelligence</i>"
            )
            pdf_nav_kb = {
                "inline_keyboard": [
                    [
                        {"text": "[Top Stories Deck]", "callback_data": "page_top_0_scan"},
                        {"text": "[Morning Pulse]", "callback_data": "menu_briefing"}
                    ],
                    [
                        {"text": "[Back to Main Menu]", "callback_data": "menu_main"}
                    ]
                ]
            }
            if send_tg_document(chat_id, pdf_path, caption=caption, reply_markup=pdf_nav_kb):
                return
    except Exception as e:
        print(f"[-] PDF compilation/delivery error: {e}")

    send_tg_message(chat_id, "Failed to compile PDF dossier. Please try again shortly.", reply_markup=get_back_button())


def handle_arcs(chat_id: Any):
    """Sends active multi-day developing story arcs."""
    arcs = list_recent_arcs(limit=5)
    msg = "<b>DEVELOPING STORY ARCS (CHRONICLES)</b>\n━━━━━━━━━━━━━━━━━━━━━━\n\n"
    if not arcs:
        msg += "No multi-day developing story arcs recorded yet.\n"
        send_tg_message(chat_id, msg, reply_markup=get_back_button())
        return

    buttons = []
    for a in arcs:
        msg += f"• <b>{html.escape(a['name'])}</b>\n"
        msg += f"   <i>{a['total_chapters']} chapters | Primary: {a['primary_entity']}</i>\n\n"
        buttons.append([{"text": f" View: {a['name'][:30]}...", "callback_data": f"arc_{a['arc_id']}"}])

    buttons.append([{"text": "[Back to Main Menu]", "callback_data": "menu_main"}])
    send_tg_message(chat_id, msg, reply_markup={"inline_keyboard": buttons})


def handle_story_arc_detail(chat_id: Any, arc_id: str):
    """Renders chronological chapters for a story arc."""
    arc_data = get_story_arc(arc_id)
    if not arc_data:
        send_tg_message(chat_id, "Story arc not found.", reply_markup=get_back_button("menu_arcs"))
        return

    meta = arc_data.get("metadata", {})
    chapters = arc_data.get("chapters", [])

    msg = f"<b>STORY SAGA: {html.escape(meta.get('name', 'Chronicle'))}</b>\n"
    msg += f"Entity: <b>{html.escape(str(meta.get('primary_entity') or 'Tech'))}</b> | Category: <i>{html.escape(str(meta.get('category') or 'Tech'))}</i>\n"
    msg += f"━━━━━━━━━━━━━━━━━━━━━━\n\n"

    from platforms.telegram_pro.config import safe_tg_href
    for c in chapters:
        msg += f"<b>Chapter {c['chapter']}: {html.escape(c['title'])}</b>\n"
        msg += f"<i>{html.escape(str(c['date']))}</i> | Signal: {c['score']}/100\n"
        if c.get("metrics"):
            msg += f" <code>{', '.join(html.escape(str(m)) for m in c['metrics'])}</code>\n"
        c_href = safe_tg_href(c.get("link"))
        if c_href:
            msg += f"<a href='{c_href}'>Read Chapter Wire</a>\n"
        msg += "\n"

    send_tg_message(chat_id, msg, reply_markup=get_back_button("menu_arcs"))


def handle_funding(chat_id: Any):
    """Sends latest venture capital and funding rounds."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT title, metrics, source, link FROM stories
        WHERE (metrics LIKE '%$%' OR metrics LIKE '%€%' OR metrics LIKE '%£%' OR metrics LIKE '%billion%' OR metrics LIKE '%million%')
        ORDER BY harvested_at DESC LIMIT 5
    """)
    rows = cursor.fetchall()
    conn.close()

    msg = "<b>LATEST VENTURE FUNDING & M&A ROUNDS</b>\n━━━━━━━━━━━━━━━━━━━━━━\n\n"
    from platforms.telegram_pro.config import safe_tg_href
    if not rows:
        msg += "No recent funding rounds recorded in current cycle.\n"
    else:
        for r in rows:
            msg += f"• <b>{html.escape(r['title'])}</b>\n"
            if r["metrics"]:
                try:
                    m_list = json.loads(r["metrics"]) if isinstance(r["metrics"], str) else r["metrics"]
                    msg += f"    <code>{', '.join(html.escape(str(m)) for m in m_list)}</code>\n"
                except Exception:
                    pass
            f_href = safe_tg_href(r["link"])
            if f_href:
                msg += f"    <a href='{f_href}'>Source</a>\n"
            msg += "\n"

    send_tg_message(chat_id, msg, reply_markup=get_back_button())


def handle_cve(chat_id: Any):
    """Sends latest CVE security advisories."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT title, summary, metrics, link FROM stories
        WHERE (metrics LIKE '%CVE-%' OR metrics LIKE '%CVSS%' OR category LIKE '%Cybersecurity%')
        ORDER BY harvested_at DESC LIMIT 5
    """)
    rows = cursor.fetchall()
    conn.close()

    msg = "<b>CRITICAL CVE ZERO-DAYS & SECURITY WIRE</b>\n━━━━━━━━━━━━━━━━━━━━━━\n\n"
    if not rows:
        msg += "No active CVE advisories in current harvest.\n"
    else:
        for r in rows:
            msg += f"<b>{html.escape(r['title'])}</b>\n"
            if r["metrics"]:
                try:
                    m_list = json.loads(r["metrics"]) if isinstance(r["metrics"], str) else r["metrics"]
                    msg += f"    <code>{', '.join(html.escape(str(m)) for m in m_list)}</code>\n"
                except Exception:
                    pass
            cve_href = safe_tg_href(r["link"])
            src_line = f" | <a href='{cve_href}'>Advisory Source</a>" if cve_href else ""
            msg += f"   {html.escape(r['summary'][:110])}...{src_line}\n\n"

    send_tg_message(chat_id, msg, reply_markup=get_back_button())


def handle_velocity(chat_id: Any):
    """Sends trending pre-viral topics."""
    trends = compute_trend_velocity()[:6]
    msg = "<b>PRE-VIRAL MOMENTUM RADAR</b>\n━━━━━━━━━━━━━━━━━━━━━━\n\n"
    msg += "Topics exhibiting exponential mention acceleration across developer wires before mainstream media saturation:\n\n"
    for t in trends:
        msg += f"• <b>{html.escape(str(t['keyword']))}</b> — {html.escape(str(t['status']))} (<code>{t['velocity_ratio']}x speedup</code>)\n"

    send_tg_message(chat_id, msg, reply_markup=get_back_button())


def handle_channels_directory(chat_id: Any):
    """Sends full directory of the 6 specialized Telegram channels."""
    msg = (
        "<b>EXTROVERTNERD INTELLIGENCE NETWORK DIRECTORY</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "Join our specialized niche intelligence feeds:\n\n"
        "<b>1. AI & Foundation Models</b>\n"
        "   └ arXiv preprints, model releases, compute benchmarks\n\n"
        "<b>2. Security & Zero-Days</b>\n"
        "   └ CVE advisories, CVSS scores, enterprise exploits\n\n"
        "<b>3. SpaceTech & DeepTech</b>\n"
        "   └ NASA discoveries, SpaceX flights, quantum physics\n\n"
        "<b>4. Dev & Cloud Infrastructure</b>\n"
        "   └ GitHub surging repos, Hacker News discussions\n\n"
        "<b>5. Startups & Venture Capital</b>\n"
        "   └ Seed/Series A-C rounds, valuations, M&A\n\n"
        "<b>6. ExtrovertNerd VIP (Master Radar)</b>\n"
        "   └ Daily visual carousels, PDF dossiers, and master briefings\n"
    )
    send_tg_message(chat_id, msg, reply_markup=get_channels_menu_keyboard())


def handle_search(chat_id: Any, query: str):
    """Executes BM25-ranked FTS5 search across stories vault and returns actionable cards."""
    if not query or len(query.strip()) < 2:
        send_tg_message(chat_id, "Please specify a keyword after /search.\n<i>Example:</i> <code>/search OpenAI</code>")
        return

    clean_query = query.strip()
    rows = search_stories_fts(clean_query, limit=4)

    if not rows:
        msg = f"No intelligence matches found for: <b>{html.escape(clean_query)}</b>.\nTry another keyword like <code>AI</code>, <code>Nvidia</code>, <code>CVE</code>, or <code>funding</code>."
        send_tg_message(chat_id, msg, reply_markup=get_back_button())
        return

    msg = f"<b>SEARCH RESULTS FOR:</b> <code>{html.escape(clean_query)}</code>\n━━━━━━━━━━━━━━━━━━━━━━\n\n"
    buttons = []
    from platforms.telegram_pro.config import safe_tg_href
    for r in rows:
        sid = str(r.get("id", ""))[:12]
        msg += f"<b>{html.escape(r.get('title', ''))}</b>\n"
        msg += f"   <i>{html.escape(str(r.get('category', 'TECH')))} | Signal: {r.get('virality_score', 0)}/100</i>\n"
        if r.get("metrics"):
            try:
                m_list = json.loads(r["metrics"]) if isinstance(r["metrics"], str) else r["metrics"]
                if m_list:
                    msg += f"    <code>{', '.join(html.escape(str(m)) for m in m_list[:3])}</code>\n"
            except Exception:
                pass
        sr_href = safe_tg_href(r.get("link"))
        if sr_href:
            msg += f"    <a href='{sr_href}'>Read Source</a>\n"
        msg += "\n"
        if sid:
            buttons.append([
                {"text": f"[Inspect: {r.get('title', '')[:20]}...]", "callback_data": f"deep_{sid}"},
                {"text": "[PDF]", "callback_data": f"pdf_{sid}"}
            ])

    buttons.append([{"text": "[Back to Main Menu]", "callback_data": "menu_main"}])
    send_tg_message(chat_id, msg, reply_markup={"inline_keyboard": buttons})


def activate_test_pro(chat_id: Any, first_name: str = "", username: str = "", user_id: Any = None) -> None:
    """Elevates a user to Pro tier for 365 days and issues VIP channel access for testing."""
    target_uid = user_id if user_id is not None else chat_id
    sub = set_user_subscription(int(target_uid), tier="pro", duration_days=365, username=username)
    vip_ch = NICHE_CATALOG["ALL_ACCESS"]["channel_id"]
    invite_link = ""
    if vip_ch:
        try:
            res = requests.post(f"{get_api_base()}/createChatInviteLink", json={
                "chat_id": vip_ch,
                "name": f"VIP: {(first_name or 'Test')[:15]}",
                "member_limit": 1
            }, timeout=8)
            if res.status_code == 200:
                invite_link = str(res.json().get("result", {}).get("invite_link") or "")
        except Exception:
            pass

    clean_name = html.escape(first_name or "Nerd")
    invite_line = (
        f"Single-use VIP Master Channel Invite:\n<a href='{html.escape(invite_link, quote=True)}'>Join Private VIP Master Channel</a>\n\n"
        if invite_link and invite_link.startswith(("http://", "https://"))
        else "VIP channel invite will be issued via /status once bot channel credentials are linked.\n\n"
    )
    pro_card = (
        f"<b>[EXTROVERTNERD PRO ACTIVATED]</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"Welcome, <b>{clean_name}</b>.\n"
        f"Your terminal account (ID: <code>{target_uid}</code>) is now elevated to <b>PRO / VIP</b> (365 days).\n\n"
        f"<b>UNLOCKED PRO CAPABILITIES FOR TESTING:</b>\n"
        f"• <b>Bespoke Signal Pager:</b> Enabled (/pager)\n"
        f"• <b>Executive PDF Memorandums:</b> Unlimited (/pdf)\n"
        f"• <b>Intelligence Interrogation:</b> Unlimited (/ask)\n"
        f"• <b>30-Day Macro VC Flows:</b> Unlocked (/analyze &lt;sector&gt; month)\n"
        f"• <b>Cross-Story Research Briefs:</b> Unlocked (/brief_me)\n"
        f"• <b>Competitor Battlecards:</b> Unlocked (/battlecard)\n"
        f"• <b>Personalized Audio Briefing:</b> Unlocked (/my_briefing)\n\n"
        f"{invite_line}"
        f"<i>ExtrovertNerd Institutional Access Granted</i>"
    )
    kb = {
        "inline_keyboard": [
            [
                {"text": "[Bespoke Signal Pager]", "callback_data": "pgr_menu"},
                {"text": "[Top Stories Deck]", "callback_data": "page_top_0_scan"}
            ],
            [
                {"text": "[Back to Main Menu]", "callback_data": "menu_main"}
            ]
        ]
    }
    send_tg_message(chat_id, pro_card, reply_markup=kb)


def handle_account_status(chat_id: Any, user_id: Any = None):
    """Displays subscriber tier, daily /ask quota, pager status, and Stripe web-sync instructions."""
    uid = user_id if user_id is not None else chat_id
    sub = get_user_subscription(uid)
    tier = str(sub.get("tier", "free")).upper()
    is_pro = bool(sub.get("is_pro", False))
    used = int(sub.get("queries_used_today", 0))
    quota_str = "Unlimited" if is_pro else f"{max(0, FREE_DAILY_QUERY_LIMIT - used)}/{FREE_DAILY_QUERY_LIMIT} remaining today"
    exp = html.escape(str(sub.get("expires_at") or "N/A (Free Tier)"))
    watch_kws = [html.escape(str(k)) for k in list_watch_keywords(uid)]

    msg = (
        f"<b>[EXTROVERTNERD SUBSCRIBER ACCOUNT]</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Telegram User ID:</b> <code>{uid}</code>\n"
        f"<b>Active Tier:</b> <b>{html.escape(tier)}</b>\n"
        f"<b>Expires At:</b> <code>{exp}</code>\n"
        f"<b>Daily /ask Quota:</b> {quota_str}\n"
        f"<b>Watchlist Keywords:</b> {', '.join(watch_kws) if watch_kws else 'None'}\n\n"
    )
    if is_pro:
        msg += (
            "<b>ACTIVE PRO PRIVILEGES:</b>\n"
            "• Signal Threshold Pager: /pager\n"
            "• Executive PDF Memorandums: /pdf\n"
            "• Context Interrogation: Unlimited /ask\n"
            "• 30-Day Macro Trajectories: /analyze &lt;sector&gt; month\n"
            "• VIP Master Channel Access"
        )
        buttons = [
            [{"text": "[Bespoke Signal Pager]", "callback_data": "pgr_menu"}],
            [{"text": "[Top Stories Deck]", "callback_data": "page_top_0_scan"}, {"text": "[Back to Main Menu]", "callback_data": "menu_main"}]
        ]
    else:
        msg += (
            "<b>WEB / STRIPE SYNC:</b>\n"
            "If you subscribed on the web portal via Stripe, run:\n"
            "<code>/link_email your@email.com CODE</code>\n"
        )
        buttons = [
            [{"text": "[Upgrade to Pro / VIP (Stars)]", "callback_data": "buy_vip"}],
            [{"text": "[Top Stories Deck]", "callback_data": "page_top_0_scan"}, {"text": "[Back to Main Menu]", "callback_data": "menu_main"}]
        ]
        if is_telegram_admin(uid):
            buttons.insert(0, [{"text": "[Activate Pro Test Mode]", "callback_data": "test_activate_pro"}])

    send_tg_message(chat_id, msg, reply_markup={"inline_keyboard": buttons})


def is_telegram_admin(user_id: int) -> bool:
    """Strictly verifies if a Telegram user_id is in TELEGRAM_ADMIN_IDS or matches TELEGRAM_ADMIN_CHAT_ID."""
    raw_ids = os.getenv("TELEGRAM_ADMIN_IDS", "").strip()
    allowed = {x.strip() for x in raw_ids.split(",") if x.strip()}
    admin_chat_id = (os.getenv("TELEGRAM_ADMIN_CHAT_ID") or TELEGRAM_ADMIN_CHAT_ID or "").strip()
    if admin_chat_id:
        allowed.add(admin_chat_id)
    return bool(allowed and str(user_id) in allowed)


def handle_link_email(chat_id: Any, email: str, link_code: str = "", user_id: Any = None):
    """Links a Telegram account to an active Stripe web subscription using a 1-time verification code."""
    uid = user_id if user_id is not None else chat_id
    res = link_telegram_to_email(uid, email, link_code=link_code)
    if res.get("linked"):
        msg = (
            f"<b>[ACCOUNT SYNCED]</b>\n"
            f"Your Telegram ID <code>{uid}</code> is now linked to <code>{html.escape(res['email'])}</code>.\n"
            f"<b>Pro Tier Active Until:</b> <code>{res.get('expires_at')}</code>\n\n"
            f"Unlocked: /pager, /pdf, unlimited /ask, and /analyze &lt;sector&gt; month."
        )
        send_tg_message(chat_id, msg, reply_markup=get_back_button())
    else:
        send_tg_message(chat_id, f"<b>[SYNC NOTICE]</b> {html.escape(res.get('reason', 'Unable to link email.'))}", reply_markup=get_back_button())


def handle_help_menu(chat_id: Any):
    """Displays clean Free vs Pro command reference for end users."""
    msg = (
        "<b>[EXTROVERTNERD COMMAND REFERENCE]</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "<b>PUBLIC &amp; FREE COMMANDS:</b>\n"
        "/start - Open Main Intelligence Terminal\n"
        "/today - Daily Morning Pulse Briefing\n"
        "/top - Interactive Story Deck (3 Perspectives)\n"
        "/search &lt;query&gt; - Full-text vault search\n"
        "/ask &lt;story_id|topic&gt; - Context interrogation (3/day free)\n"
        "/funding - Latest Venture Funding &amp; M&amp;A\n"
        "/cve - Critical Zero-Day Advisories\n"
        "/velocity - Pre-Viral Momentum Radar\n"
        "/account - Check tier, quota &amp; Stripe sync\n"
        "/link_email &lt;email&gt; - Sync Stripe web Pro account\n\n"
        "<b>PRO / VIP COMMANDS ($29/mo or 500 Stars):</b>\n"
        "/pager - Configure Deal Floor &amp; CVSS DM alerts\n"
        "/watch &lt;keyword&gt; - Add entity alert (e.g. /watch Nvidia)\n"
        "/unwatch &lt;keyword&gt; - Remove entity alert\n"
        "/watchlist - View active watchlist keywords\n"
        "/pdf &lt;story_id&gt; - Download 2-Page Executive PDF Dossier\n"
        "/analyze &lt;sector&gt; month - 30-Day Macro VC Report\n"
        "/vip - Upgrade via 1-Tap Telegram Stars"
    )
    send_tg_message(chat_id, msg, reply_markup=get_back_button())


def register_bot_commands():
    """Registers native Telegram slash command menu via setMyCommands."""
    if not TELEGRAM_BOT_TOKEN:
        return
    commands = [
        {"command": "start", "description": "Open ExtrovertNerd Intelligence Terminal"},
        {"command": "pulse", "description": "Daily Morning Pulse briefing (5 balanced sectors)"},
        {"command": "today", "description": "Daily Morning Pulse briefing"},
        {"command": "top", "description": "Interactive Top Stories deck"},
        {"command": "search", "description": "Search intelligence vault"},
        {"command": "ask", "description": "Context-anchored Q&A on a story"},
        {"command": "pager", "description": "Configure bespoke Signal Pager"},
        {"command": "watch", "description": "Add entity alert keyword (Pro)"},
        {"command": "my_briefing", "description": "Personalized Pro audio briefing"},
        {"command": "brief_me", "description": "Cross-story research brief (Pro)"},
        {"command": "battlecard", "description": "Competitor dossier (Pro)"},
        {"command": "team_brief", "description": "Forwardable team summary (Pro)"},
        {"command": "role", "description": "Set role lens: engineer|founder|investor"},
        {"command": "contrarian", "description": "High-hype vs low-conviction radar"},
        {"command": "recap", "description": "Weekly 60s saga catch-up"},
        {"command": "pdf", "description": "Download 2-page PDF dossier (Pro)"},
        {"command": "account", "description": "View tier, quota & Stripe sync"},
        {"command": "help", "description": "Full command reference"}
    ]
    try:
        requests.post(f"{get_api_base()}/setMyCommands", json={"commands": commands}, timeout=8)
    except Exception:
        pass


def handle_story_deep_dive(chat_id: Any, story_token: str):
    """Renders comprehensive intelligence breakdown for a story link."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM stories WHERE id LIKE ? OR title LIKE ? LIMIT 1", (f"%{story_token}%", f"%{story_token}%"))
    row = cur.fetchone()
    conn.close()

    if not row:
        send_tg_message(chat_id, "Story not found or has been archived.", reply_markup=get_back_button())
        return

    r = dict(row)
    deep_text = render_briefing_perspective(r, perspective="deep")
    sid = str(r["id"])[:12]

    kb = {
        "inline_keyboard": [
            [
                {"text": "[Audio Briefing]", "callback_data": f"play_audio_{sid}"},
                {"text": "[Visual Card]", "callback_data": f"view_card_{sid}"}
            ],
            [
                {"text": "[Executive PDF Dossier]", "callback_data": "download_pdf"},
                {"text": "[Interrogate Q&A]", "callback_data": f"deep_{sid}"}
            ],
            [
                {"text": "[1-Tap Share]", "callback_data": f"menu_share_{sid}_0"},
                {"text": "[Bookmark]", "callback_data": f"bmk_{sid}"}
            ],
            [
                {"text": "[Back to Deck]", "callback_data": "page_top_0_scan"},
                {"text": "[Main Menu]", "callback_data": "menu_main"}
            ]
        ]
    }
    send_tg_message(chat_id, deep_text, reply_markup=kb)


def get_user_alert_prefs(user_id: int) -> Dict[str, int]:
    init_bot_db()
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT ai, cve, funding, space FROM user_alert_prefs WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    conn.close()
    if not row:
        return {"ai": 1, "cve": 1, "funding": 1, "space": 1}
    return {"ai": row[0], "cve": row[1], "funding": row[2], "space": row[3]}


def toggle_user_alert_pref(user_id: int, topic: str) -> Dict[str, int]:
    init_bot_db()
    prefs = get_user_alert_prefs(user_id)
    if topic in prefs:
        prefs[topic] = 0 if prefs[topic] == 1 else 1

    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO user_alert_prefs (user_id, ai, cve, funding, space, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            ai = excluded.ai,
            cve = excluded.cve,
            funding = excluded.funding,
            space = excluded.space,
            updated_at = excluded.updated_at
    """, (user_id, prefs["ai"], prefs["cve"], prefs["funding"], prefs["space"], time.strftime("%Y-%m-%d %H:%M:%S")))
    conn.commit()
    conn.close()
    return prefs


def handle_alerts_menu(chat_id: Any, user_id: int):
    """Renders interactive toggle menu for notification preferences."""
    prefs = get_user_alert_prefs(user_id)
    msg = (
        "<b>BREAKING INTELLIGENCE ALERT PREFERENCES</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "Customize which breaking news topics trigger direct DM notifications from the bot:\n\n"
        "<i>Tap a category below to toggle notifications ON or OFF:</i>"
    )

    def icon(val):
        return "[ON]" if val == 1 else "[OFF]"

    keyboard = {
        "inline_keyboard": [
            [{"text": f" AI & LLM Models: {icon(prefs['ai'])}", "callback_data": "toggle_ai"}],
            [{"text": f" Critical CVEs (CVSS > 9.0): {icon(prefs['cve'])}", "callback_data": "toggle_cve"}],
            [{"text": f" Mega-Rounds (>$50M): {icon(prefs['funding'])}", "callback_data": "toggle_funding"}],
            [{"text": f" DeepTech & Quantum: {icon(prefs['space'])}", "callback_data": "toggle_space"}],
            [{"text": "[Back to Main Menu]", "callback_data": "menu_main"}]
        ]
    }
    send_tg_message(chat_id, msg, reply_markup=keyboard)


def send_stars_invoice(chat_id: Any, user_id: int, niche_key: str = "ALL_ACCESS"):
    """Sends native Telegram Stars invoice for ExtrovertNerd Pro / VIP membership."""
    spec = NICHE_CATALOG.get(niche_key, NICHE_CATALOG["ALL_ACCESS"])
    url = f"{get_api_base()}/sendInvoice"
    payload = {
        "chat_id": chat_id,
        "title": "ExtrovertNerd Pro Intelligence Pass",
        "description": "Unlock Bespoke Signal Pager, Executive PDF Memorandums, Unlimited Q&A Interrogation, and VIP Master Wire.",
        "payload": f"sub_pro_{user_id}_{int(time.time())}",
        "currency": "XTR",  # Telegram Stars
        "prices": [{"label": "ExtrovertNerd Pro (1 Month)", "amount": 500}],
        "provider_token": ""  # Native Telegram Stars leaves provider_token empty
    }
    try:
        r = requests.post(url, json=payload, timeout=10)
        if r.status_code != 200:
            pricing_url = os.getenv("PUBLIC_PORTAL_URL", "https://extrovertnerd.ravichauhanbhai26.workers.dev").strip().rstrip("/") + "/pricing"
            fallback_msg = (
                "<b>[EXTROVERTNERD PRO SUBSCRIPTION]</b>\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n"
                "Price: <b>$29.00 USD / month</b> (500 Telegram Stars)\n\n"
                "Stars checkout is temporarily unavailable here. Complete your subscription safely on the portal:\n\n"
                f"<a href='{html.escape(pricing_url, quote=True)}'>Open ExtrovertNerd Pricing &amp; Portal</a>"
            )
            send_tg_message(chat_id, fallback_msg, reply_markup=get_back_button())
    except Exception as e:
        print(f"[-] Stars invoice notice: {e}")


def handle_support_info(chat_id: Any):
    """Explains how to send a support inquiry or message admin."""
    msg = (
        "<b>SUPPORT & ADMIN CONTACT DESK</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "Have a question, feedback, or custom intelligence request?\n\n"
        "Simply send a message starting with <b>/support</b> followed by your text:\n\n"
        "<i>Example:</i>\n"
        "<code>/support I would like to suggest a new AI research source</code>\n\n"
        "Your message will be routed directly to the ExtrovertNerd engineering desk!"
    )
    send_tg_message(chat_id, msg, reply_markup=get_back_button())


def handle_support_forward(sender_chat_id: Any, user_name: str, username: str, query_text: str):
    """Forwards a user's inquiry directly to the configured Admin support chat."""
    clean_user = f"@{html.escape(username)}" if username else f"User {html.escape(str(user_name or ''))}"
    admin_alert = (
        f"<b>NEW SUPPORT INQUIRY RECEIVED</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>From:</b> {clean_user} (ID: <code>{sender_chat_id}</code>)\n"
        f"<b>Time:</b> {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())}\n\n"
        f"<b>Message:</b>\n{html.escape(query_text)}\n\n"
        f"<i>Reply to user with ID {sender_chat_id} directly.</i>"
    )
    admin_target = (os.getenv("TELEGRAM_ADMIN_CHAT_ID") or TELEGRAM_ADMIN_CHAT_ID or "").strip()
    if admin_target:
        send_tg_message(admin_target, admin_alert)

    ack_msg = (
        "<b>Message Received!</b>\n\n"
        "Your inquiry has been forwarded directly to our desk. "
        "A team member will review it shortly. Thank you!"
    )
    send_tg_message(sender_chat_id, ack_msg)


def handle_admin_broadcast(chat_id: Any, target: str, message: str):
    """Broadcasts an announcement to the selected channel or all channels."""
    broadcast_text = (
        f"<b>[EXTROVERTNERD OFFICIAL BROADCAST]</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"{html.escape(message)}\n\n"
        f"<i>Broadcasted by Engineering Desk</i>"
    )

    targets = []
    if target.upper() == "ALL":
        targets = [spec["channel_id"] for spec in NICHE_CATALOG.values() if spec.get("channel_id")]
    elif target.upper() in NICHE_CATALOG:
        targets = [NICHE_CATALOG[target.upper()]["channel_id"]]
    else:
        targets = [target]

    success_count = 0
    for cid in targets:
        if send_tg_message(cid, broadcast_text):
            success_count += 1

    send_tg_message(chat_id, f" Broadcast dispatched successfully to {success_count}/{len(targets)} channel(s).")


def handle_admin_stats(chat_id: Any):
    """Renders live system statistics for admin."""
    stats = get_vault_stats()
    msg = (
        "<b>EXTROVERTNERD NETWORK TELEMETRY</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"• <b>Total Verified Stories:</b> {stats.get('total_stories', 0)}\n"
        f"• <b>Active Story Arcs:</b> {stats.get('active_arcs', 0)}\n"
        f"• <b>Subscribed Email Readers:</b> {stats.get('total_subscribers', 0)}\n"
        f"• <b>Configured Channels:</b> {len(NICHE_CATALOG)}\n\n"
        "<b>Categories Indexed:</b>\n"
    )
    for cat, count in list(stats.get("categories", {}).items())[:6]:
        msg += f"  - {cat}: {count}\n"

    send_tg_message(chat_id, msg, reply_markup=get_back_button())


def handle_inline_query(inline_query_id: str, query: str):
    """Processes inline query (@extrovertNerd_news_bot <query>) for sharing news in any chat."""
    conn = get_db_connection()
    cur = conn.cursor()
    param = f"%{query}%" if query else "%"
    cur.execute("""
        SELECT * FROM stories
        WHERE title LIKE ? OR summary LIKE ?
        ORDER BY virality_score DESC LIMIT 6
    """, (param, param))
    rows = cur.fetchall()
    conn.close()

    from platforms.telegram_pro.config import safe_tg_href
    results = []
    for r in rows:
        title = r["title"]
        summary = r["summary"] or ""
        link = r["link"] or ""
        sid = r["id"]
        in_href = safe_tg_href(link)
        src_line = f"<a href='{in_href}'>Read Full Source</a>\n\n" if in_href else ""

        card_text = (
            f"<b>{html.escape(title)}</b>\n\n"
            f"{html.escape(summary)}\n\n"
            f"{src_line}"
            f"<i>Shared via @extrovertNerd_news_bot</i>"
        )

        results.append({
            "type": "article",
            "id": str(sid),
            "title": title[:70],
            "description": summary[:90],
            "input_message_content": {
                "message_text": card_text,
                "parse_mode": "HTML",
                "disable_web_page_preview": False
            },
            "reply_markup": {
                "inline_keyboard": [
                    [{"text": " View in Bot", "url": f"https://t.me/extrovertNerd_news_bot?start=story_{str(sid)[:10]}"}],
                    [{"text": " Source", "url": link}]
                ]
            }
        })

    url = f"{get_api_base()}/answerInlineQuery"
    try:
        requests.post(url, json={"inline_query_id": inline_query_id, "results": results, "cache_time": 30}, timeout=6)
    except Exception as e:
        print(f"[-] Inline query answer notice: {e}")


def process_telegram_update(update: Dict[str, Any]) -> None:
    """Processes a single incoming Telegram update from polling or webhook."""
    # 1. Handle Inline Search Queries (@bot <query>)
    if "inline_query" in update:
        iq = update["inline_query"]
        handle_inline_query(iq["id"], iq.get("query", ""))
        return

    # 2. Handle Pre-Checkout Query for Telegram Stars
    if "pre_checkout_query" in update:
        pcq = update["pre_checkout_query"]
        requests.post(f"{get_api_base()}/answerPreCheckoutQuery", json={"pre_checkout_query_id": pcq["id"], "ok": True}, timeout=6)
        return

    # 3. Handle Inline Button Clicks (Callbacks)
    if "callback_query" in update:
        cb = update["callback_query"]
        cb_id = cb["id"]
        cb_data = cb.get("data", "")
        sender_id = cb["from"]["id"]
        msg_obj = cb.get("message", {})
        msg_id = msg_obj.get("message_id")
        chat_type = msg_obj.get("chat", {}).get("type", "private")
        is_channel_click = chat_type in ("channel", "supergroup", "group")
        answer_callback_query(cb_id)

        if cb_data == "noop":
            return

        # Multi-perspective and paged deck router: page_top_{page}_{perspective}
        elif cb_data.startswith("page_top_"):
            parts = cb_data.split("_")
            target_page = int(parts[2]) if len(parts) > 2 else 0
            perspective = parts[3] if len(parts) > 3 else "scan"
            edit_id = msg_id if not is_channel_click else None
            handle_paged_top(sender_id, page=target_page, perspective=perspective, message_id=edit_id)

        # Reaction toggling: rx_{type}_{sid}_{page}_{perspective}
        elif cb_data.startswith("rx_"):
            parts = cb_data.split("_")
            rx_type = parts[1]
            story_token = parts[2] if len(parts) > 2 else ""
            page_num = int(parts[3]) if len(parts) > 3 else 0
            persp = parts[4] if len(parts) > 4 else "scan"

            added, counts = toggle_story_reaction(story_token, sender_id, rx_type)
            rx_labels = {"fire": "High Signal", "bulb": "Breakthrough", "hype": "Overhyped"}
            rx_label = rx_labels.get(rx_type, rx_type)
            feedback = f"[Signal Recorded] Marked as {rx_label} ({counts.get(rx_type, 1)})" if added else "[Reaction Removed]"
            answer_callback_query(cb_id, text=feedback, show_alert=False)

            # Re-render card with updated reaction counters if in private deck view
            if msg_id and not is_channel_click:
                handle_paged_top(sender_id, page=page_num, perspective=persp, message_id=msg_id)

        # Audio playback: play_audio_{sid}
        elif cb_data.startswith("play_audio_"):
            story_token = cb_data[11:]
            handle_audio_briefing(sender_id, story_token)

        # Visual card: view_card_{sid}
        elif cb_data.startswith("view_card_"):
            story_token = cb_data[10:]
            handle_card_preview(sender_id, story_token)

        # Share sheet menu: menu_share_{sid}_{page}
        elif cb_data.startswith("menu_share_"):
            parts = cb_data.split("_")
            story_token = parts[2]
            page_num = int(parts[3]) if len(parts) > 3 else 0
            edit_id = msg_id if not is_channel_click else None
            handle_share_menu(sender_id, story_token, return_page=page_num, message_id=edit_id)

        # Copy Markdown snippet: copy_md_{sid}
        elif cb_data.startswith("copy_md_"):
            story_token = cb_data[8:]
            handle_copy_markdown(sender_id, story_token)

        # Bookmark toggle
        elif cb_data.startswith("bmk_"):
            story_token = cb_data[4:]
            saved = handle_bookmark_toggle(sender_id, story_token)
            feedback = "[Saved] Story saved to your bookmarks. Use /saved to view." if saved else "[Removed] Removed from bookmarks."
            answer_callback_query(cb_id, text=feedback, show_alert=True)

        # Deep dive
        elif cb_data.startswith("deep_"):
            story_token = cb_data[5:]
            handle_story_deep_dive(sender_id, story_token)

        # Arc detail
        elif cb_data.startswith("arc_"):
            arc_id = cb_data[4:]
            handle_story_arc_detail(sender_id, arc_id)

        # Standard menus
        elif cb_data.startswith("anl_"):
            parts = cb_data.split("_")
            timeframe = parts[-1] if parts[-1] in ["day", "month"] else "day"
            genre = "_".join(parts[1:-1]) if parts[-1] in ["day", "month"] else parts[1]
            if timeframe == "month":
                access = check_feature_access(sender_id, "month_analysis")
                if not access["granted"]:
                    paywall_text = format_paywall_card("30-Day Macro Sector & VC Flow Analysis", sender_id)
                    send_tg_message(sender_id, paywall_text, reply_markup=build_paywall_keyboard(sender_id))
                    return
            edit_id = msg_id if not is_channel_click else None
            handle_on_demand_analysis(sender_id, genre, timeframe=timeframe, message_id=edit_id)
        elif cb_data == "menu_briefing":
            handle_daily_briefing(sender_id)
        elif cb_data == "menu_podcast":
            handle_voice_podcast(sender_id)
        elif cb_data == "menu_saved":
            handle_saved_bookmarks(sender_id, sender_id)
        elif cb_data == "download_pdf":
            access = check_feature_access(sender_id, "pdf")
            if not access["granted"]:
                paywall_text = format_paywall_card("Executive PDF Dossier", sender_id)
                send_tg_message(sender_id, paywall_text, reply_markup=build_paywall_keyboard(sender_id))
            else:
                handle_download_pdf(sender_id)
        elif cb_data == "menu_top10":
            handle_top10(sender_id)
        elif cb_data == "menu_arcs":
            handle_arcs(sender_id)
        elif cb_data == "menu_funding":
            handle_funding(sender_id)
        elif cb_data == "menu_cve":
            handle_cve(sender_id)
        elif cb_data == "menu_velocity":
            handle_velocity(sender_id)
        elif cb_data == "menu_channels":
            handle_channels_directory(sender_id)
        elif cb_data == "menu_alerts":
            handle_alerts_menu(sender_id, sender_id)
        elif cb_data.startswith("toggle_"):
            topic = cb_data[7:]
            toggle_user_alert_pref(sender_id, topic)
            handle_alerts_menu(sender_id, sender_id)
        elif cb_data in ["buy_vip", "buy_vip_stars"]:
            send_stars_invoice(sender_id, sender_id, "ALL_ACCESS")
        elif cb_data == "menu_support":
            handle_support_info(sender_id)
        elif cb_data.startswith("persp_"):
            parts = cb_data.split("_")
            persp_mode = parts[1]
            if len(parts) > 2 and parts[2] in ["30s", "specs", "market", "threat"]:
                persp_mode = f"{parts[1]}_{parts[2]}"
                sid_token = parts[3] if len(parts) > 3 else ""
                ch_key = parts[4] if len(parts) > 4 else "ALL_ACCESS"
            else:
                sid_token = parts[2] if len(parts) > 2 else ""
                ch_key = parts[3] if len(parts) > 3 else "ALL_ACCESS"

            story_obj = get_story_by_id(sid_token)
            if story_obj:
                p_text = format_perspective_post(story_obj, perspective=persp_mode, channel_key=ch_key)
                p_kb = build_perspective_keyboard(story_obj, current_perspective=persp_mode, channel_key=ch_key)
                if msg_id and not is_channel_click:
                    edit_tg_message(sender_id, msg_id, p_text, reply_markup=p_kb)
                else:
                    send_tg_message(sender_id, p_text, reply_markup=p_kb)

        elif cb_data.startswith("conv_"):
            parts = cb_data.split("_")
            vote_t = "signal" if len(parts) > 1 and parts[1] == "sig" else "overhype"
            sid_token = parts[2] if len(parts) > 2 else ""
            c_stats = cast_conviction_vote(sid_token, sender_id, vote_t)
            answer_callback_query(cb_id, text=f"[Vote Recorded] {c_stats['signal_pct']}% Signal Consensus", show_alert=False)

        elif cb_data.startswith("saga_"):
            parts = cb_data.split("_")
            sid_token = parts[1] if len(parts) > 1 else ""
            c_idx = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
            saga_text = format_saga_chapter_post(sid_token, chapter_idx=c_idx)
            saga_kb = build_saga_keyboard(sid_token, chapter_idx=c_idx)
            if msg_id and not is_channel_click:
                edit_tg_message(sender_id, msg_id, saga_text, reply_markup=saga_kb)
            else:
                send_tg_message(sender_id, saga_text, reply_markup=saga_kb)

        elif cb_data.startswith("askvec_"):
            access = check_feature_access(sender_id, "ask")
            if not access["granted"]:
                paywall_text = format_paywall_card(f"Unlimited Interrogation ({access['reason']})", sender_id)
                send_tg_message(sender_id, paywall_text, reply_markup=build_paywall_keyboard(sender_id))
            else:
                parts = cb_data.split("_")
                vec_k = parts[1] if len(parts) > 1 else "stack"
                sid_token = parts[2] if len(parts) > 2 else ""
                story_obj = get_story_by_id(sid_token)
                if story_obj:
                    if access["tier"] == "free":
                        increment_user_query_count(sender_id)
                    def _run_tg_ask(uid=sender_id, st=story_obj, vk=vec_k, sid_tok=sid_token):
                        try:
                            ans_text = answer_interrogation_vector(st, vk)
                            send_tg_message(uid, ans_text, reply_markup=build_interrogation_keyboard(sid_tok))
                        except Exception as ask_err:
                            print(f"[BOT ASK ERROR] {ask_err}")
                    import threading
                    threading.Thread(target=_run_tg_ask, daemon=True).start()

        elif cb_data == "test_activate_pro":
            if not is_telegram_admin(sender_id):
                send_tg_message(sender_id, "<b>[ACCESS DENIED]</b> Admin privileges required.")
                return
            activate_test_pro(sender_id, cb["from"].get("first_name", "Nerd"), cb["from"].get("username", ""))
            return

        elif cb_data.startswith("pgr_"):
            access = check_feature_access(sender_id, "pager")
            if not access["granted"]:
                paywall_text = format_paywall_card("Bespoke Signal Pager", sender_id)
                send_tg_message(sender_id, paywall_text, reply_markup=build_paywall_keyboard(sender_id))
            else:
                setting_k = cb_data[4:]
                if setting_k and setting_k != "menu":
                    toggle_pager_filter(sender_id, setting_k)
                p_menu = format_pager_menu(sender_id)
                p_kb = build_pager_keyboard(sender_id)
                if msg_id and not is_channel_click:
                    edit_tg_message(sender_id, msg_id, p_menu, reply_markup=p_kb)
                else:
                    send_tg_message(sender_id, p_menu, reply_markup=p_kb)

        elif cb_data == "menu_main":
            handle_start(sender_id, cb["from"].get("first_name", "Nerd"))
        return

    # 4. Handle Text Messages and Commands
    if "message" in update:
        msg = update["message"]
        chat_id = msg["chat"]["id"]
        text = msg.get("text", "").strip()
        user = msg.get("from", {})
        sender_uid = user.get("id", chat_id)
        user_first = user.get("first_name", "Nerd")
        username = user.get("username", "")

        # Check for successful payment
        if "successful_payment" in msg:
            pay = msg["successful_payment"]
            vip_ch = NICHE_CATALOG["ALL_ACCESS"]["channel_id"]
            invite_link = ""
            if vip_ch:
                try:
                    res = requests.post(f"{get_api_base()}/createChatInviteLink", json={
                        "chat_id": vip_ch,
                        "name": f"VIP: {user_first[:15]}",
                        "member_limit": 1
                    }, timeout=8)
                    if res.status_code == 200:
                        invite_link = str(res.json().get("result", {}).get("invite_link") or "")
                except Exception:
                    pass

            set_user_subscription(int(sender_uid), tier="pro", duration_days=30, payment_id=pay.get("telegram_payment_charge_id", ""), username=username)

            invite_block = (
                f"Your single-use invite link to the private VIP Master Channel:\n"
                f"<a href='{html.escape(invite_link, quote=True)}'>Join Private VIP Master Channel</a>\n\n"
                if invite_link and invite_link.startswith(("http://", "https://"))
                else "Run /status or message @extrovertnerd support if you need your channel invite link.\n\n"
            )
            congrats = (
                f"<b>[PAYMENT CONFIRMED: {pay['total_amount']} STARS]</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"Welcome to <b>ExtrovertNerd Pro Intelligence</b>.\n\n"
                f"Your institutional privileges are now activated:\n"
                f"• <b>Bespoke Signal Pager:</b> Enabled (/pager)\n"
                f"• <b>Executive PDF Memorandums:</b> Unlimited (/pdf)\n"
                f"• <b>Intelligence Interrogation:</b> Unlimited (/ask)\n"
                f"• <b>30-Day VC Flows &amp; Multiples:</b> Unlocked (/analyze)\n\n"
                f"{invite_block}"
                f"<i>ExtrovertNerd Institutional Access Granted</i>"
            )
            send_tg_message(chat_id, congrats)
            return

        if text.startswith("/start"):
            parts = text.split(maxsplit=1)
            arg = parts[1] if len(parts) > 1 else ""
            handle_start(chat_id, user_first, payload_arg=arg)
        elif text.startswith("/today") or text.startswith("/pulse") or text.startswith("/briefing") or text.startswith("/morning_pulse"):
            handle_daily_briefing(chat_id)
        elif text.startswith("/dispatch"):
            if not is_telegram_admin(sender_uid):
                send_tg_message(chat_id, "<b>[ACCESS DENIED]</b> Admin privileges required.")
                return
            send_tg_message(chat_id, "<b>[TRIGGERING BROADCAST DISPATCH]</b>\n<i>Compiling verified milestones, audio podcast, and PDF dossier for the channel...</i>")
            try:
                from autonomous_engine import check_and_dispatch_scheduled_editions
                res = check_and_dispatch_scheduled_editions(dry_run=False, force=True)
                send_tg_message(chat_id, f"<b>[DISPATCH COMPLETE]</b> Dispatched scheduled edition: <code>{', '.join(res) if res else 'Executed'}</code> to VIP Master Channel.", reply_markup=get_back_button())
            except Exception as e:
                send_tg_message(chat_id, f"<b>[DISPATCH NOTICE]</b> {html.escape(str(e))}", reply_markup=get_back_button())
        elif text.startswith("/voice") or text.startswith("/podcast"):
            handle_voice_podcast(chat_id)
        elif text.startswith("/saved") or text.startswith("/bookmarks"):
            handle_saved_bookmarks(chat_id, sender_uid)
        elif text.startswith("/top"):
            handle_paged_top(chat_id, page=0, perspective="scan")
        elif text.startswith("/analyze"):
            parts = text.split()
            topic = parts[1] if len(parts) > 1 else "startups"
            timeframe = parts[2] if len(parts) > 2 else "day"
            if timeframe == "month":
                access = check_feature_access(sender_uid, "month_analysis")
                if not access["granted"]:
                    paywall_text = format_paywall_card("30-Day Macro Sector & VC Flow Analysis", sender_uid)
                    send_tg_message(chat_id, paywall_text, reply_markup=build_paywall_keyboard(sender_uid))
                    return
            handle_on_demand_analysis(chat_id, topic, timeframe=timeframe)
        elif text.startswith("/pdf"):
            parts = text.split(maxsplit=1)
            if len(parts) > 1 and parts[1].strip():
                handle_story_pdf_delivery(chat_id, parts[1].strip())
            else:
                access = check_feature_access(sender_uid, "pdf")
                if not access["granted"]:
                    paywall_text = format_paywall_card("Executive PDF Dossier", sender_uid)
                    send_tg_message(chat_id, paywall_text, reply_markup=build_paywall_keyboard(sender_uid))
                else:
                    handle_download_pdf(chat_id)
        elif text.startswith("/dossier"):
            parts = text.split(maxsplit=1)
            sid_token = parts[1].strip() if len(parts) > 1 else ""
            handle_story_pdf_delivery(chat_id, sid_token)
        elif text.startswith("/pager") or text.startswith("/filters"):
            access = check_feature_access(sender_uid, "pager")
            if not access["granted"]:
                paywall_text = format_paywall_card("Bespoke Signal Pager", sender_uid)
                send_tg_message(chat_id, paywall_text, reply_markup=build_paywall_keyboard(sender_uid))
            else:
                p_menu = format_pager_menu(sender_uid)
                send_tg_message(chat_id, p_menu, reply_markup=build_pager_keyboard(sender_uid))
        elif text.startswith("/ask"):
            q = text[4:].strip()
            if q:
                access = check_feature_access(sender_uid, "ask")
                if not access["granted"]:
                    paywall_text = format_paywall_card(f"Unlimited Interrogation ({access['reason']})", sender_uid)
                    send_tg_message(chat_id, paywall_text, reply_markup=build_paywall_keyboard(sender_uid))
                else:
                    if access["tier"] == "free":
                        increment_user_query_count(sender_uid)
                    story_obj = get_story_by_id(q)
                    if story_obj:
                        menu_text = format_interrogation_menu(story_obj)
                        send_tg_message(chat_id, menu_text, reply_markup=build_interrogation_keyboard(str(story_obj.get('id', q))))
                    else:
                        handle_search(chat_id, q)
            else:
                send_tg_message(chat_id, "<b>[INTERROGATION PROMPT]</b>\nUsage: <code>/ask &lt;story_id or query&gt;</code>")
        elif text.startswith("/saga"):
            q = text[5:].strip()
            if q:
                saga_text = format_saga_chapter_post(q, chapter_idx=0)
                send_tg_message(chat_id, saga_text, reply_markup=build_saga_keyboard(q, chapter_idx=0))
            else:
                handle_arcs(chat_id)
        elif text.startswith("/grant"):
            if not is_telegram_admin(sender_uid):
                send_tg_message(chat_id, "<b>[ACCESS DENIED]</b> Admin privileges required.")
                return
            parts = text.split()
            if len(parts) > 1 and parts[1].isdigit():
                target_u = int(parts[1])
                t_tier = parts[2] if len(parts) > 2 else "pro"
                set_user_subscription(target_u, tier=t_tier, duration_days=30)
                send_tg_message(chat_id, f"<b>[ACCESS GRANTED]</b> User <code>{target_u}</code> elevated to <b>{html.escape(t_tier.upper())}</b> (30 days).")
            else:
                send_tg_message(chat_id, "Usage: <code>/grant &lt;user_id&gt; [pro|vip]</code>")
        elif text.startswith("/test_pro") or text.startswith("/claim_pro") or text.startswith("/pro_me"):
            if not is_telegram_admin(sender_uid):
                send_tg_message(chat_id, "<b>[ACCESS DENIED]</b> Admin privileges required. Use /upgrade for Pro access.")
                return
            activate_test_pro(chat_id, user_first, username, user_id=sender_uid)
        elif text.startswith("/upgrade") or text.startswith("/pro"):
            paywall_text = format_paywall_card("ExtrovertNerd Pro Intelligence Membership", sender_uid)
            send_tg_message(chat_id, paywall_text, reply_markup=build_paywall_keyboard(sender_uid))
        elif text.startswith("/help"):
            handle_help_menu(chat_id)
        elif text.startswith("/account") or text.startswith("/status"):
            handle_account_status(chat_id, user_id=sender_uid)
        elif text.startswith("/link_email"):
            parts = text.split(maxsplit=2)
            if len(parts) < 3:
                send_tg_message(chat_id, "Usage: <code>/link_email your@email.com CODE</code>\nGenerate your 6-char code from the Web Portal.")
            else:
                handle_link_email(chat_id, parts[1], parts[2], user_id=sender_uid)
        elif text.startswith("/watchlist"):
            kws = [html.escape(str(k)) for k in list_watch_keywords(sender_uid)]
            send_tg_message(chat_id, f"<b>[ACTIVE WATCHLIST]</b>\n{', '.join(kws) if kws else 'No keywords configured. Use /watch &lt;keyword&gt;.'}", reply_markup=get_back_button())
        elif text.startswith("/watch"):
            access = check_feature_access(sender_uid, "pager")
            if not access["granted"]:
                send_tg_message(chat_id, format_paywall_card("Entity Watchlist Alerts", sender_uid), reply_markup=build_paywall_keyboard(sender_uid))
            else:
                kw = text[6:].strip()
                if add_watch_keyword(sender_uid, kw):
                    send_tg_message(chat_id, f"<b>[WATCHLIST UPDATED]</b> Added <code>{html.escape(kw.lower())}</code>.")
                else:
                    send_tg_message(chat_id, "Usage: <code>/watch &lt;company or topic&gt;</code>")
        elif text.startswith("/unwatch"):
            kw = text[8:].strip()
            if kw and remove_watch_keyword(sender_uid, kw):
                send_tg_message(chat_id, f"<b>[WATCHLIST UPDATED]</b> Removed <code>{html.escape(kw.lower())}</code>.")
            else:
                send_tg_message(chat_id, "Keyword not found in your watchlist.")
        elif text.startswith("/role"):
            arg = text[5:].strip().lower()
            if not arg:
                cur_role = get_user_role(sender_uid)
                send_tg_message(chat_id, f"<b>[ROLE LENS]</b> Current: <code>{html.escape(cur_role)}</code>\nUsage: <code>/role engineer|founder|investor|general</code>")
            else:
                try:
                    saved_r = set_user_role(sender_uid, arg)
                    send_tg_message(chat_id, f"<b>[ROLE LENS UPDATED]</b> Active lens: <code>{html.escape(saved_r.upper())}</code>.")
                except ValueError as ve:
                    send_tg_message(chat_id, f"<b>[ROLE NOTICE]</b> {html.escape(str(ve))}")
        elif text.startswith("/contrarian"):
            send_tg_message(chat_id, format_contrarian_radar(limit=5), reply_markup=get_back_button())
        elif text.startswith("/recap"):
            send_tg_message(chat_id, format_weekly_recap(limit=3), reply_markup=get_back_button())
        elif text.startswith("/my_briefing"):
            access = check_feature_access(sender_uid, "brief_me")
            if not access["granted"]:
                send_tg_message(chat_id, format_paywall_card("Personalized Pro Audio Briefing", sender_uid), reply_markup=build_paywall_keyboard(sender_uid))
            else:
                p_stories = build_personalized_briefing_stories(sender_uid, limit=5)
                summary_msg = format_personalized_briefing_text(sender_uid, p_stories)
                send_tg_message(chat_id, summary_msg, reply_markup=get_back_button())
                try:
                    audio_path = synthesize_daily_briefing_audio(p_stories)
                    if audio_path and os.path.exists(audio_path):
                        send_telegram_audio(chat_id, audio_path, title="ExtrovertNerd Personalized Pro Briefing")
                except Exception:
                    pass
        elif text.startswith("/brief_me"):
            access = check_feature_access(sender_uid, "brief_me")
            if not access["granted"]:
                send_tg_message(chat_id, format_paywall_card("Cross-Story Research Brief", sender_uid), reply_markup=build_paywall_keyboard(sender_uid))
            else:
                topic_arg = text[9:].strip()
                if not topic_arg:
                    send_tg_message(chat_id, "Usage: <code>/brief_me &lt;topic&gt;</code>\n<i>Example:</i> <code>/brief_me inference chips</code>")
                else:
                    send_tg_message(chat_id, format_cross_story_brief_tg(topic_arg), reply_markup=get_back_button())
        elif text.startswith("/battlecard"):
            access = check_feature_access(sender_uid, "battlecard")
            if not access["granted"]:
                send_tg_message(chat_id, format_paywall_card("Competitor Battlecard", sender_uid), reply_markup=build_paywall_keyboard(sender_uid))
            else:
                ent_arg = text[11:].strip()
                if not ent_arg:
                    send_tg_message(chat_id, "Usage: <code>/battlecard &lt;company&gt;</code>\n<i>Example:</i> <code>/battlecard Nvidia</code>")
                else:
                    send_tg_message(chat_id, format_entity_battlecard_tg(ent_arg), reply_markup=get_back_button())
        elif text.startswith("/team_brief"):
            access = check_feature_access(sender_uid, "team_brief")
            if not access["granted"]:
                send_tg_message(chat_id, format_paywall_card("Forwardable Team Brief", sender_uid), reply_markup=build_paywall_keyboard(sender_uid))
            else:
                sid_arg = text[11:].strip()
                if not sid_arg:
                    send_tg_message(chat_id, "Usage: <code>/team_brief &lt;story_id&gt;</code>")
                else:
                    tb = format_team_brief(sid_arg)
                    send_tg_message(chat_id, tb or "Story not found for team brief.", reply_markup=get_back_button())
        elif text.startswith("/search"):
            now_s = time.time()
            sb = _TG_SEARCH_HITS.get(str(sender_uid), []) if "_TG_SEARCH_HITS" in globals() else []
            sb = [t for t in sb if now_s - t < 60]
            if len(sb) >= 10:
                send_tg_message(chat_id, "<b>[RATE LIMIT]</b> Search limit reached (10/min). Please wait a moment.")
            else:
                sb.append(now_s)
                if "_TG_SEARCH_HITS" not in globals():
                    globals()["_TG_SEARCH_HITS"] = {}
                globals()["_TG_SEARCH_HITS"][str(sender_uid)] = sb
                q = text[7:].strip()
                handle_search(chat_id, q)
        elif text.startswith("/alerts"):
            handle_alerts_menu(chat_id, sender_uid)
        elif text.startswith("/arc"):
            handle_arcs(chat_id)
        elif text.startswith("/funding"):
            handle_funding(chat_id)
        elif text.startswith("/cve"):
            handle_cve(chat_id)
        elif text.startswith("/velocity"):
            handle_velocity(chat_id)
        elif text.startswith("/channels"):
            handle_channels_directory(chat_id)
        elif text.startswith("/vip"):
            send_stars_invoice(chat_id, user.get("id", chat_id), "ALL_ACCESS")
        elif text.startswith("/stats"):
            if not is_telegram_admin(user.get("id", chat_id)):
                send_tg_message(chat_id, "<b>[ACCESS DENIED]</b> Admin privileges required.")
            else:
                handle_admin_stats(chat_id)
        elif text.startswith("/broadcast"):
            if not is_telegram_admin(user.get("id", chat_id)):
                send_tg_message(chat_id, "<b>[ACCESS DENIED]</b> Admin privileges required.")
                return
            parts = text.split(maxsplit=2)
            if len(parts) < 3:
                send_tg_message(chat_id, "Usage: <code>/broadcast &lt;all|AI_RESEARCH|...&gt; &lt;message&gt;</code>")
            else:
                handle_admin_broadcast(chat_id, parts[1], parts[2])
        elif text.startswith("/support"):
            query_body = text[8:].strip()
            if not query_body:
                send_tg_message(chat_id, "Please include your question or feedback after /support.\n<i>Example:</i> <code>/support How do I access VIP?</code>")
            else:
                handle_support_forward(chat_id, user_first, username, query_body)


def run_bot_service():
    """Continuous polling loop for @extrovertNerd_news_bot with single-instance lock and exponential backoff."""
    init_bot_db()
    from config import DATA_DIR
    from vault import acquire_process_lock, release_process_lock
    lock_fh = acquire_process_lock("telegram_bot", lock_dir=DATA_DIR, nonblocking=True)
    if lock_fh is None:
        print("[-] Bot service lock already held by another process; exiting to prevent 409 Conflict.")
        BOT_RUNTIME_STATE["last_error"] = "Skipped duplicate bot poller (lock held)"
        return

    print("\n[OK] ExtrovertNerd Enterprise Bot Service Started!")
    print("   Listening on: @extrovertNerd_news_bot...")
    register_bot_commands()

    offset = 0
    fail_streak = 0
    BOT_RUNTIME_STATE["is_running"] = True
    try:
        while True:
            try:
                token = get_bot_token()
                if not token:
                    time.sleep(3)
                    continue

                BOT_RUNTIME_STATE["last_poll_ts"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                url = f"{get_api_base()}/getUpdates?offset={offset}&timeout=20"
                resp = requests.get(url, timeout=25)
                if resp.status_code == 409:
                    fail_streak += 1
                    backoff_s = min(120, 15 * (2 ** min(3, fail_streak - 1)))
                    BOT_RUNTIME_STATE["last_error"] = f"409 Conflict (another poller or webhook active); backoff {backoff_s}s"
                    print(f"[-] Bot polling 409 Conflict; backing off {backoff_s}s...")
                    if fail_streak == 4:
                        try:
                            from autonomous_engine import notify_admin_failure
                            notify_admin_failure("Telegram bot hit 4 consecutive 409 Conflict polling errors.")
                        except Exception:
                            pass
                    time.sleep(backoff_s)
                    continue
                if resp.status_code != 200:
                    fail_streak += 1
                    time.sleep(min(60, 2 ** min(5, fail_streak)))
                    continue

                data = resp.json()
                if not data.get("ok"):
                    fail_streak += 1
                    time.sleep(min(60, 2 ** min(5, fail_streak)))
                    continue

                fail_streak = 0
                BOT_RUNTIME_STATE["last_error"] = ""
                for update in data.get("result", []):
                    offset = update["update_id"] + 1
                    BOT_RUNTIME_STATE["last_update_id"] = update["update_id"]
                    BOT_RUNTIME_STATE["updates_processed"] += 1
                    try:
                        process_telegram_update(update)
                    except Exception as ue:
                        print(f"[-] Bot update dispatch notice: {ue}")

            except KeyboardInterrupt:
                print("\n[!] Bot service stopped.")
                BOT_RUNTIME_STATE["is_running"] = False
                break
            except Exception as e:
                fail_streak += 1
                BOT_RUNTIME_STATE["last_error"] = str(e)
                backoff_s = min(60, 2 ** min(5, fail_streak))
                print(f"[-] Bot polling loop notice (streak={fail_streak}, sleep={backoff_s}s): {e}")
                if fail_streak == 5:
                    try:
                        from autonomous_engine import notify_admin_failure
                        notify_admin_failure(f"Telegram bot polling failed 5 consecutive times: {e}")
                    except Exception:
                        pass
                time.sleep(backoff_s)
    finally:
        BOT_RUNTIME_STATE["is_running"] = False
        release_process_lock(lock_fh)


if __name__ == "__main__":
    run_bot_service()
