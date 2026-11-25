#!/usr/bin/env python3
"""
ExtrovertNerd Enterprise Telegram Intelligence Bot Service
Features:
 - Interactive Terminal Reader (/start, /help, /top, /arcs, /funding, /cve, /velocity)
 - Natural Language Full-Text Search (/search <query>)
 - Deep-Dive Story Breakdowns (/start story_<id>)
 - Inline Search Query Sharing (@extrovertNerd_news_bot <keyword>)
 - Personalized Alert Preferences (/alerts toggle buttons)
 - Native Telegram Stars Payments (sendInvoice XTR) & Single-Use Private Invite Links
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
import requests
from typing import Dict, Any, List, Optional
from dotenv import load_dotenv

# Ensure environment is loaded
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_PRO_BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_ADMIN_CHAT_ID = os.getenv("TELEGRAM_VIP_CHANNEL_ID") or os.getenv("TELEGRAM_CHAT_ID", "").strip()
API_BASE = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}"

# Import database & intelligence engines
from config import DATA_DIR
from vault import get_db_connection, list_recent_arcs, get_vault_stats, get_story_arc
from velocity import compute_trend_velocity
from platforms.telegram_pro.config import NICHE_CATALOG


def init_alerts_table():
    """Initializes user notification preferences table in tech vault."""
    conn = get_db_connection()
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
    conn.commit()
    conn.close()


init_alerts_table()


def send_tg_message(chat_id: Any, text: str, reply_markup: Dict = None) -> bool:
    """Sends HTML formatted message to Telegram user or channel."""
    if not TELEGRAM_BOT_TOKEN:
        return False
    url = f"{API_BASE}/sendMessage"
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


def answer_callback_query(callback_query_id: str, text: str = "", show_alert: bool = False):
    """Dismisses Telegram's loading spinner on button click."""
    url = f"{API_BASE}/answerCallbackQuery"
    try:
        requests.post(
            url,
            json={"callback_query_id": callback_query_id, "text": text, "show_alert": show_alert},
            timeout=5
        )
    except Exception:
        pass


def get_back_button() -> Dict[str, Any]:
    return {"inline_keyboard": [[{"text": "⬅️ Back to Main Menu", "callback_data": "menu_main"}]]}


def get_main_menu_keyboard() -> Dict[str, Any]:
    """Generates the interactive tap-button menu."""
    return {
        "inline_keyboard": [
            [
                {"text": "🔥 Top 10 Executive Briefing", "callback_data": "menu_top10"},
                {"text": "⏳ Story Arcs (Sagas)", "callback_data": "menu_arcs"}
            ],
            [
                {"text": "💰 Venture Funding Deals", "callback_data": "menu_funding"},
                {"text": "🛡️ Critical CVE Zero-Days", "callback_data": "menu_cve"}
            ],
            [
                {"text": "📈 Pre-Viral Velocity Radar", "callback_data": "menu_velocity"},
                {"text": "🔔 Alert Preferences", "callback_data": "menu_alerts"}
            ],
            [
                {"text": "📢 All 6 Niche Channels", "callback_data": "menu_channels"},
                {"text": "👑 Join VIP Radar (Stars)", "callback_data": "buy_vip"}
            ],
            [
                {"text": "💬 Support & Inquiries", "callback_data": "menu_support"}
            ]
        ]
    }


def get_channels_menu_keyboard() -> Dict[str, Any]:
    """Generates keyboard buttons representing each specialized channel with direct join links."""
    buttons = []
    for key, spec in NICHE_CATALOG.items():
        link = spec.get("invite_link")
        if link:
            buttons.append([{"text": f"👉 Join {spec.get('title', key)}", "url": link}])
        else:
            buttons.append([{"text": spec.get("title", key), "callback_data": f"chan_{key}"}])
    buttons.append([{"text": "⬅️ Back to Main Menu", "callback_data": "menu_main"}])
    return {"inline_keyboard": buttons}


# Aliases for test suites
build_main_menu = get_main_menu_keyboard
build_channels_menu = get_channels_menu_keyboard


def handle_start(chat_id: Any, user_first_name: str, payload_arg: str = ""):
    """Sends the welcome terminal card or routes deep links."""
    if payload_arg and payload_arg.startswith("story_"):
        story_token = payload_arg[6:].strip()
        handle_story_deep_dive(chat_id, story_token)
        return

    stats = get_vault_stats()
    welcome_text = (
        f"⚡ <b>EXTROVERTNERD TECH INTELLIGENCE TERMINAL</b>\n\n"
        f"Welcome, <b>{html.escape(user_first_name)}</b>! 👋\n\n"
        f"This terminal is powered autonomously by the ExtrovertNerd Intelligence Vault, "
        f"continuously indexing <b>{stats.get('total_stories', 0)} verified milestones</b> across "
        f"foundation AI, cybersecurity exploits, silicon compute, and venture capital.\n\n"
        f"💡 <i>Tip: You can type <code>/search &lt;query&gt;</code> to search the database or use the menu below:</i>"
    )
    send_tg_message(chat_id, welcome_text, reply_markup=get_main_menu_keyboard())


def handle_top10(chat_id: Any):
    """Fetches top ranked stories with metrics & impact."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM stories
        ORDER BY virality_score DESC, harvested_at DESC LIMIT 5
    """)
    rows = cursor.fetchall()
    conn.close()

    msg = "🔥 <b>TOP 5 EXECUTIVE BRIEFING & HIGH-SIGNAL WIRE</b>\n───────────────\n\n"
    for r in rows:
        title = html.escape(r["title"])
        score = r["virality_score"]
        cat = r["category"]
        source = r["source"]
        why = r["why_it_matters"]

        msg += f"⚡ <b>{title}</b>\n"
        msg += f"   <i>Signal: {score}/100 | {cat}</i>\n"

        if r["metrics"]:
            try:
                m_list = json.loads(r["metrics"]) if isinstance(r["metrics"], str) else r["metrics"]
                if m_list:
                    msg += f"📊 <b>Metrics:</b> {html.escape(', '.join(m_list))}\n"
            except Exception:
                pass

        if why:
            msg += f"💡 <i>{why}</i>\n"

        if r["link"]:
            msg += f"🔗 <a href='{r['link']}'>Read on {source}</a>\n"
        msg += "\n"

    send_tg_message(chat_id, msg, reply_markup=get_back_button())


def handle_arcs(chat_id: Any):
    """Sends active developing story arcs."""
    arcs = list_recent_arcs(limit=3)
    if not arcs:
        send_tg_message(chat_id, "⏳ No active developing story arcs right now.", reply_markup=get_back_button())
        return

    msg = "⏳ <b>ACTIVE DEVELOPING STORY ARCS (CHRONOLOGICAL SAGAS)</b>\n───────────────\n\n"
    for arc in arcs:
        title = html.escape(arc["arc_title"])
        count = arc["chapter_count"]
        msg += f"📌 <b>{title}</b> ({count} Chapters)\n"
        timeline = arc.get("timeline", [])
        if timeline:
            for ch in timeline[-3:]:
                msg += f"   └ <i>{ch.get('date', 'Prior')} [{ch.get('source', 'Wire')}]: {html.escape(ch.get('title', '')[:55])}...</i>\n"
        msg += "\n"

    send_tg_message(chat_id, msg, reply_markup=get_back_button())


def handle_funding(chat_id: Any):
    """Sends latest venture funding rounds and M&A."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT title, metrics, source, link FROM stories
        WHERE (metrics LIKE '%$%' OR metrics LIKE '%€%' OR metrics LIKE '%£%' OR metrics LIKE '%billion%' OR metrics LIKE '%million%')
        ORDER BY harvested_at DESC LIMIT 5
    """)
    rows = cursor.fetchall()
    conn.close()

    msg = "💰 <b>LATEST VENTURE FUNDING & M&A ROUNDS</b>\n───────────────\n\n"
    if not rows:
        msg += "No recent funding rounds recorded in current cycle.\n"
    else:
        for r in rows:
            msg += f"• <b>{html.escape(r['title'])}</b>\n"
            if r["metrics"]:
                try:
                    m_list = json.loads(r["metrics"]) if isinstance(r["metrics"], str) else r["metrics"]
                    msg += f"   📊 <code>{', '.join(m_list)}</code>\n"
                except Exception:
                    pass
            if r["link"]:
                msg += f"   🔗 <a href='{r['link']}'>Source</a>\n"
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

    msg = "🛡️ <b>CRITICAL CVE ZERO-DAYS & SECURITY WIRE</b>\n───────────────\n\n"
    if not rows:
        msg += "No active CVE advisories in current harvest.\n"
    else:
        for r in rows:
            msg += f"🚨 <b>{html.escape(r['title'])}</b>\n"
            if r["metrics"]:
                try:
                    m_list = json.loads(r["metrics"]) if isinstance(r["metrics"], str) else r["metrics"]
                    msg += f"   ⚠️ <code>{', '.join(m_list)}</code>\n"
                except Exception:
                    pass
            msg += f"   {html.escape(r['summary'][:110])}...\n\n"

    send_tg_message(chat_id, msg, reply_markup=get_back_button())


def handle_velocity(chat_id: Any):
    """Sends trending pre-viral topics."""
    trends = compute_trend_velocity()[:6]
    msg = "📈 <b>PRE-VIRAL MOMENTUM RADAR</b>\n───────────────\n\n"
    msg += "Topics exhibiting exponential mention acceleration across developer wires before mainstream media saturation:\n\n"
    for t in trends:
        msg += f"• <b>{t['keyword']}</b> — {t['status']} (<code>{t['velocity_ratio']}x speedup</code>)\n"

    send_tg_message(chat_id, msg, reply_markup=get_back_button())


def handle_channels_directory(chat_id: Any):
    """Sends full directory of the 6 specialized Telegram channels."""
    msg = (
        "📢 <b>EXTROVERTNERD INTELLIGENCE NETWORK DIRECTORY</b>\n"
        "───────────────\n\n"
        "Join our specialized niche intelligence feeds:\n\n"
        "🤖 <b>1. AI & Foundation Models</b>\n"
        "   └ arXiv preprints, model releases, compute benchmarks\n\n"
        "🛡️ <b>2. Security & Zero-Days</b>\n"
        "   └ CVE advisories, CVSS scores, enterprise exploits\n\n"
        "🚀 <b>3. SpaceTech & DeepTech</b>\n"
        "   └ NASA discoveries, SpaceX flights, quantum physics\n\n"
        "💻 <b>4. Dev & Cloud Infrastructure</b>\n"
        "   └ GitHub surging repos, Hacker News discussions\n\n"
        "💰 <b>5. Startups & Venture Capital</b>\n"
        "   └ Seed/Series A-C rounds, valuations, M&A\n\n"
        "👑 <b>6. ExtrovertNerd VIP (Master Radar)</b>\n"
        "   └ Daily visual carousels, PDF dossiers, and master briefings\n"
    )
    send_tg_message(chat_id, msg, reply_markup=get_channels_menu_keyboard())


def handle_search(chat_id: Any, query: str):
    """Executes full-text search across stories vault and returns formatted cards."""
    if not query or len(query.strip()) < 2:
        send_tg_message(chat_id, "🔍 Please specify a keyword after /search.\n<i>Example:</i> <code>/search OpenAI</code>")
        return

    clean_query = query.strip()
    conn = get_db_connection()
    cur = conn.cursor()
    param = f"%{clean_query}%"
    cur.execute("""
        SELECT * FROM stories
        WHERE title LIKE ? OR summary LIKE ? OR metrics LIKE ? OR primary_entity LIKE ?
        ORDER BY virality_score DESC, harvested_at DESC LIMIT 4
    """, (param, param, param, param))
    rows = cur.fetchall()
    conn.close()

    if not rows:
        msg = f"🔍 No intelligence matches found for: <b>{html.escape(clean_query)}</b>.\nTry another keyword like <code>AI</code>, <code>Nvidia</code>, <code>CVE</code>, or <code>funding</code>."
        send_tg_message(chat_id, msg, reply_markup=get_back_button())
        return

    msg = f"🔍 <b>SEARCH RESULTS FOR:</b> <code>{html.escape(clean_query)}</code>\n───────────────\n\n"
    for r in rows:
        msg += f"⚡ <b>{html.escape(r['title'])}</b>\n"
        msg += f"   <i>{r['category']} | Signal: {r['virality_score']}/100</i>\n"
        if r["metrics"]:
            try:
                m_list = json.loads(r["metrics"]) if isinstance(r["metrics"], str) else r["metrics"]
                if m_list:
                    msg += f"   📊 <code>{', '.join(m_list)}</code>\n"
            except Exception:
                pass
        if r["link"]:
            msg += f"   🔗 <a href='{r['link']}'>Read Source</a>\n"
        msg += "\n"

    send_tg_message(chat_id, msg, reply_markup=get_back_button())


def handle_story_deep_dive(chat_id: Any, story_token: str):
    """Renders comprehensive intelligence breakdown for a story link."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM stories WHERE id LIKE ? OR title LIKE ? LIMIT 1", (f"%{story_token}%", f"%{story_token}%"))
    row = cur.fetchone()
    conn.close()

    if not row:
        send_tg_message(chat_id, "⚠️ Story not found or has been archived.", reply_markup=get_back_button())
        return

    r = dict(row)
    msg = f"🔬 <b>INTELLIGENCE DEEP-DIVE DOSSIER</b>\n───────────────\n\n"
    msg += f"<b>{html.escape(r['title'])}</b>\n"
    msg += f"<i>Signal: {r['virality_score']}/100 | {r['category']} | {r['source']}</i>\n\n"

    if r.get("summary"):
        msg += f"<b>Executive Summary:</b>\n{html.escape(r['summary'])}\n\n"

    if r.get("metrics"):
        try:
            m_list = json.loads(r["metrics"]) if isinstance(r["metrics"], str) else r["metrics"]
            if m_list:
                msg += f"📊 <b>Extracted Hard Metrics:</b>\n"
                for m in m_list:
                    msg += f"• <code>{html.escape(m)}</code>\n"
                msg += "\n"
        except Exception:
            pass

    if r.get("key_quotes"):
        try:
            q_list = json.loads(r["key_quotes"]) if isinstance(r["key_quotes"], str) else r["key_quotes"]
            if q_list:
                msg += f"💬 <b>Direct Quotes:</b>\n<i>\"{html.escape(q_list[0])}\"</i>\n\n"
        except Exception:
            pass

    if r.get("why_it_matters"):
        msg += f"💡 <b>Strategic Importance:</b>\n{html.escape(r['why_it_matters'])}\n\n"

    if r.get("link"):
        msg += f"🔗 <a href='{r['link']}'>Direct Announcement / Paper Link</a>\n"

    send_tg_message(chat_id, msg, reply_markup=get_back_button())


def get_user_alert_prefs(user_id: int) -> Dict[str, int]:
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT ai, cve, funding, space FROM user_alert_prefs WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    conn.close()
    if not row:
        return {"ai": 1, "cve": 1, "funding": 1, "space": 1}
    return {"ai": row[0], "cve": row[1], "funding": row[2], "space": row[3]}


def toggle_user_alert_pref(user_id: int, topic: str) -> Dict[str, int]:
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
        "🔔 <b>BREAKING INTELLIGENCE ALERT PREFERENCES</b>\n"
        "───────────────\n"
        "Customize which breaking news topics trigger direct DM notifications from the bot:\n\n"
        "<i>Tap a category below to toggle notifications ON or OFF:</i>"
    )

    def icon(val):
        return "✅ ON" if val == 1 else "❌ OFF"

    keyboard = {
        "inline_keyboard": [
            [{"text": f"🤖 AI & LLM Models: {icon(prefs['ai'])}", "callback_data": "toggle_ai"}],
            [{"text": f"🛡️ Critical CVEs (CVSS > 9.0): {icon(prefs['cve'])}", "callback_data": "toggle_cve"}],
            [{"text": f"💰 Mega-Rounds (>$50M): {icon(prefs['funding'])}", "callback_data": "toggle_funding"}],
            [{"text": f"🚀 DeepTech & Quantum: {icon(prefs['space'])}", "callback_data": "toggle_space"}],
            [{"text": "⬅️ Back to Main Menu", "callback_data": "menu_main"}]
        ]
    }
    send_tg_message(chat_id, msg, reply_markup=keyboard)


def send_stars_invoice(chat_id: Any, user_id: int, niche_key: str = "ALL_ACCESS"):
    """Sends native Telegram Stars invoice for VIP / niche channel membership."""
    spec = NICHE_CATALOG.get(niche_key, NICHE_CATALOG["ALL_ACCESS"])
    url = f"{API_BASE}/sendInvoice"
    payload = {
        "chat_id": chat_id,
        "title": f"👑 {spec['title']} (Monthly)",
        "description": f"Unlock private access to {spec['description']}",
        "payload": f"sub_{niche_key}_{user_id}_{int(time.time())}",
        "currency": "XTR",  # Telegram Stars
        "prices": [{"label": spec["title"], "amount": spec.get("stars", 750)}],
        "provider_token": ""  # Native Telegram Stars leaves provider_token empty
    }
    try:
        r = requests.post(url, json=payload, timeout=10)
        if r.status_code != 200:
            # Fallback note if stars not active on bot token
            fallback_msg = (
                f"👑 <b>{spec['title']} Subscription</b>\n"
                f"───────────────\n"
                f"Price: <b>${spec['price_usd']}/month</b> ({spec.get('stars', 750)} Telegram Stars)\n\n"
                f"To complete your subscription, access the channel directly using the link below:\n\n"
                f"👉 <a href='{spec.get('invite_link', '')}'>Open {spec['title']}</a>"
            )
            send_tg_message(chat_id, fallback_msg, reply_markup=get_back_button())
    except Exception as e:
        print(f"[-] Stars invoice notice: {e}")


def handle_support_info(chat_id: Any):
    """Explains how to send a support inquiry or message admin."""
    msg = (
        "💬 <b>SUPPORT & ADMIN CONTACT DESK</b>\n"
        "───────────────\n\n"
        "Have a question, feedback, or custom intelligence request?\n\n"
        "Simply send a message starting with <b>/support</b> followed by your text:\n\n"
        "<i>Example:</i>\n"
        "<code>/support I would like to suggest a new AI research source</code>\n\n"
        "Your message will be routed directly to the ExtrovertNerd engineering desk!"
    )
    send_tg_message(chat_id, msg, reply_markup=get_back_button())


def handle_support_forward(sender_chat_id: Any, user_name: str, username: str, query_text: str):
    """Forwards a user's inquiry directly to the Admin / VIP channel."""
    clean_user = f"@{username}" if username else f"User {user_name}"
    admin_alert = (
        f"📩 <b>NEW SUPPORT INQUIRY RECEIVED</b>\n"
        f"───────────────\n"
        f"<b>From:</b> {clean_user} (ID: <code>{sender_chat_id}</code>)\n"
        f"<b>Time:</b> {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())}\n\n"
        f"<b>Message:</b>\n{html.escape(query_text)}\n\n"
        f"<i>Reply to user with ID {sender_chat_id} directly.</i>"
    )
    if TELEGRAM_ADMIN_CHAT_ID:
        send_tg_message(TELEGRAM_ADMIN_CHAT_ID, admin_alert)

    ack_msg = (
        "✅ <b>Message Received!</b>\n\n"
        "Your inquiry has been forwarded directly to our desk. "
        "A team member will review it shortly. Thank you!"
    )
    send_tg_message(sender_chat_id, ack_msg)


def handle_admin_broadcast(chat_id: Any, target: str, message: str):
    """Broadcasts an announcement to the selected channel or all channels."""
    broadcast_text = (
        f"📢 <b>[EXTROVERTNERD OFFICIAL BROADCAST]</b>\n"
        f"───────────────\n\n"
        f"{html.escape(message)}\n\n"
        f"<i>Broadcasted by Engineering Desk</i>"
    )

    targets = []
    if target.upper() == "ALL":
        targets = [spec["channel_id"] for spec in NICHE_CATALOG.values() if spec.get("channel_id")]
    elif target.upper() in NICHE_CATALOG:
        targets = [NICHE_CATALOG[target.upper()]["channel_id"]]
    else:
        # Check if chat ID directly provided
        targets = [target]

    success_count = 0
    for cid in targets:
        if send_tg_message(cid, broadcast_text):
            success_count += 1

    send_tg_message(chat_id, f"✅ Broadcast dispatched successfully to {success_count}/{len(targets)} channel(s).")


def handle_admin_stats(chat_id: Any):
    """Renders live system statistics for admin."""
    stats = get_vault_stats()
    msg = (
        "📊 <b>EXTROVERTNERD NETWORK TELEMETRY</b>\n"
        "───────────────\n\n"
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

    results = []
    for r in rows:
        title = r["title"]
        summary = r["summary"] or ""
        link = r["link"] or "https://t.me/extrovertNerd_news_bot"
        sid = r["id"]

        card_text = (
            f"⚡ <b>{html.escape(title)}</b>\n\n"
            f"{html.escape(summary)}\n\n"
            f"🔗 <a href='{link}'>Read Full Source</a>\n\n"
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
                    [{"text": "🤖 View in Bot", "url": f"https://t.me/extrovertNerd_news_bot?start=story_{str(sid)[:10]}"}],
                    [{"text": "🔗 Source", "url": link}]
                ]
            }
        })

    url = f"{API_BASE}/answerInlineQuery"
    try:
        requests.post(url, json={"inline_query_id": inline_query_id, "results": results, "cache_time": 30}, timeout=6)
    except Exception as e:
        print(f"[-] Inline query answer notice: {e}")


def run_bot_service():
    """Continuous polling loop for @extrovertNerd_news_bot."""
    print(f"\n🤖 ExtrovertNerd Enterprise Bot Service Started!")
    print(f"   Listening on: @extrovertNerd_news_bot...")

    offset = 0
    while True:
        try:
            url = f"{API_BASE}/getUpdates?offset={offset}&timeout=20"
            resp = requests.get(url, timeout=25)
            if resp.status_code != 200:
                time.sleep(2)
                continue

            data = resp.json()
            if not data.get("ok"):
                time.sleep(2)
                continue

            for update in data.get("result", []):
                offset = update["update_id"] + 1

                # 1. Handle Inline Search Queries (@bot <query>)
                if "inline_query" in update:
                    iq = update["inline_query"]
                    handle_inline_query(iq["id"], iq.get("query", ""))
                    continue

                # 2. Handle Pre-Checkout Query for Telegram Stars
                if "pre_checkout_query" in update:
                    pcq = update["pre_checkout_query"]
                    requests.post(f"{API_BASE}/answerPreCheckoutQuery", json={"pre_checkout_query_id": pcq["id"], "ok": True}, timeout=6)
                    continue

                # 3. Handle Inline Button Clicks (Callbacks)
                if "callback_query" in update:
                    cb = update["callback_query"]
                    cb_id = cb["id"]
                    cb_data = cb.get("data", "")
                    sender_id = cb["from"]["id"]
                    answer_callback_query(cb_id)

                    if cb_data.startswith("rx_"):
                        # User reacted to a channel post
                        rx_type = "High Signal 🔥" if "fire" in cb_data else "Insightful 💡"
                        answer_callback_query(cb_id, text=f"Noted! Marked as {rx_type}", show_alert=False)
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
                    elif cb_data == "buy_vip":
                        send_stars_invoice(sender_id, sender_id, "ALL_ACCESS")
                    elif cb_data == "menu_support":
                        handle_support_info(sender_id)
                    elif cb_data == "menu_main":
                        handle_start(sender_id, cb["from"].get("first_name", "Nerd"))
                    continue

                # 4. Handle Text Messages and Commands
                if "message" in update:
                    msg = update["message"]
                    chat_id = msg["chat"]["id"]
                    text = msg.get("text", "").strip()
                    user = msg.get("from", {})
                    user_first = user.get("first_name", "Nerd")
                    username = user.get("username", "")

                    # Check for successful payment
                    if "successful_payment" in msg:
                        pay = msg["successful_payment"]
                        vip_ch = NICHE_CATALOG["ALL_ACCESS"]["channel_id"]
                        invite_link = NICHE_CATALOG["ALL_ACCESS"].get("invite_link", "https://t.me/+iVNY5Qu7BDpjNmQ9")
                        try:
                            # Generate single-use link
                            res = requests.post(f"{API_BASE}/createChatInviteLink", json={
                                "chat_id": vip_ch,
                                "name": f"VIP: {user_first[:15]}",
                                "member_limit": 1
                            }, timeout=8)
                            if res.status_code == 200:
                                invite_link = res.json().get("result", {}).get("invite_link", invite_link)
                        except Exception:
                            pass

                        congrats = (
                            f"🎉 <b>PAYMENT CONFIRMED ({pay['total_amount']} Stars)!</b>\n\n"
                            f"Welcome to the <b>ExtrovertNerd VIP Master Radar</b>.\n\n"
                            f"Here is your private single-use invite link:\n"
                            f"👉 <a href='{invite_link}'>Join VIP Master Radar</a>\n\n"
                            f"Enjoy daily PDF dossiers and unrestricted access!"
                        )
                        send_tg_message(chat_id, congrats)
                        continue

                    if text.startswith("/start"):
                        parts = text.split(maxsplit=1)
                        arg = parts[1] if len(parts) > 1 else ""
                        handle_start(chat_id, user_first, payload_arg=arg)
                    elif text.startswith("/help"):
                        handle_start(chat_id, user_first)
                    elif text.startswith("/search"):
                        q = text[7:].strip()
                        handle_search(chat_id, q)
                    elif text.startswith("/alerts"):
                        handle_alerts_menu(chat_id, user.get("id", chat_id))
                    elif text.startswith("/today") or text.startswith("/top"):
                        handle_top10(chat_id)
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
                        handle_admin_stats(chat_id)
                    elif text.startswith("/broadcast"):
                        parts = text.split(maxsplit=2)
                        if len(parts) < 3:
                            send_tg_message(chat_id, "⚠️ Usage: <code>/broadcast &lt;all|AI_RESEARCH|...&gt; &lt;message&gt;</code>")
                        else:
                            handle_admin_broadcast(chat_id, parts[1], parts[2])
                    elif text.startswith("/support"):
                        query_body = text[8:].strip()
                        if not query_body:
                            send_tg_message(chat_id, "⚠️ Please include your question or feedback after /support.\n<i>Example:</i> <code>/support How do I access VIP?</code>")
                        else:
                            handle_support_forward(chat_id, user_first, username, query_body)

        except KeyboardInterrupt:
            print("\n[!] Bot service stopped.")
            break
        except Exception as e:
            print(f"[-] Bot polling loop notice: {e}")
            time.sleep(3)


if __name__ == "__main__":
    run_bot_service()
