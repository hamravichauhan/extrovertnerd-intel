import os
import time
import html
import requests
from typing import Dict, Any, List
from dotenv import load_dotenv

# Ensure environment is loaded
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_ADMIN_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
API_BASE = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}"

# Import database & intelligence engines
from vault import get_db_connection, list_recent_arcs, get_vault_stats
from velocity import compute_trend_velocity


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


def answer_callback_query(callback_query_id: str, text: str = ""):
    """Dismisses Telegram's loading spinner on button click."""
    url = f"{API_BASE}/answerCallbackQuery"
    try:
        requests.post(url, json={"callback_query_id": callback_query_id, "text": text}, timeout=5)
    except Exception:
        pass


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
                {"text": "📢 All 6 Niche Channels", "callback_data": "menu_channels"}
            ],
            [
                {"text": "💬 Support / Contact Admin", "callback_data": "menu_support"}
            ]
        ]
    }


def get_channels_menu_keyboard() -> Dict[str, Any]:
    """Generates keyboard buttons representing each specialized channel."""
    from platforms.telegram_pro.config import NICHE_CATALOG
    buttons = []
    for key, spec in NICHE_CATALOG.items():
        buttons.append([{"text": spec.get("title", key), "callback_data": f"chan_{key}"}])
    buttons.append([{"text": "⬅️ Back to Main Menu", "callback_data": "menu_main"}])
    return {"inline_keyboard": buttons}


# Aliases for external test suites and callers
build_main_menu = get_main_menu_keyboard
build_channels_menu = get_channels_menu_keyboard


def handle_start(chat_id: Any, user_first_name: str):
    """Sends the welcome terminal card with interactive menu buttons."""
    stats = get_vault_stats()
    welcome_text = (
        f"⚡ <b>EXTROVERTNERD TECH INTELLIGENCE TERMINAL</b>\n\n"
        f"Welcome, <b>{html.escape(user_first_name)}</b>! 👋\n\n"
        f"This terminal is powered autonomously by the Antigravity Intelligence Vault, "
        f"continuously indexing <b>{stats.get('total_stories', 0)} verified milestones</b> across "
        f"foundation AI, cybersecurity exploits, silicon compute, and venture capital.\n\n"
        f"👇 <i>Select an intelligence feed or action below:</i>"
    )
    send_tg_message(chat_id, welcome_text, reply_markup=get_main_menu_keyboard())


def handle_top10(chat_id: Any):
    """Fetches top ranked stories with metrics & impact."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT title, summary, why_it_matters, source, link, virality_score, metrics, key_quotes
        FROM stories
        ORDER BY virality_score DESC, harvested_at DESC
        LIMIT 5
    """)
    rows = cursor.fetchall()
    conn.close()

    if not rows:
        send_tg_message(chat_id, "[-] No stories currently in vault. Run pipeline to harvest.")
        return

    msg = "🔥 <b>TOP 5 STRATEGIC DEVELOPMENTS TODAY</b>\n───────────────\n\n"
    for idx, r in enumerate(rows, start=1):
        title = html.escape(r["title"])
        source = html.escape(r["source"] or "Verified")
        score = r["virality_score"]
        why = html.escape(r["why_it_matters"] or "")

        msg += f"<b>{idx}. {title}</b>\n"
        msg += f"<i>Signal: {score}/100 | {source}</i>\n"

        if r["metrics"]:
            try:
                import json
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

    back_button = {"inline_keyboard": [[{"text": "⬅️ Back to Main Menu", "callback_data": "menu_main"}]]}
    send_tg_message(chat_id, msg, reply_markup=back_button)


def handle_arcs(chat_id: Any):
    """Sends active developing story arcs."""
    arcs = list_recent_arcs(limit=3)
    if not arcs:
        send_tg_message(chat_id, "⏳ No active developing story arcs right now.")
        return

    msg = "⏳ <b>ACTIVE DEVELOPING STORY ARCS (CHRONOLOGICAL SAGAS)</b>\n───────────────\n\n"
    for arc in arcs:
        title = html.escape(arc["arc_title"])
        count = arc["chapter_count"]
        msg += f"📌 <b>{title}</b> ({count} Chapters)\n"
        timeline = arc.get("timeline", [])
        if timeline:
            for ch in timeline[-3:]:
                msg += f"   └ <i>{ch['date']} [{ch['source']}]: {html.escape(ch['title'][:55])}...</i>\n"
        msg += "\n"

    back_button = {"inline_keyboard": [[{"text": "⬅️ Back to Main Menu", "callback_data": "menu_main"}]]}
    send_tg_message(chat_id, msg, reply_markup=back_button)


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
                    import json
                    m_list = json.loads(r["metrics"]) if isinstance(r["metrics"], str) else r["metrics"]
                    msg += f"   📊 <code>{', '.join(m_list)}</code>\n"
                except Exception:
                    pass
            if r["link"]:
                msg += f"   🔗 <a href='{r['link']}'>Source</a>\n"
            msg += "\n"

    back_button = {"inline_keyboard": [[{"text": "⬅️ Back to Main Menu", "callback_data": "menu_main"}]]}
    send_tg_message(chat_id, msg, reply_markup=back_button)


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
                    import json
                    m_list = json.loads(r["metrics"]) if isinstance(r["metrics"], str) else r["metrics"]
                    msg += f"   ⚠️ <code>{', '.join(m_list)}</code>\n"
                except Exception:
                    pass
            msg += f"   {html.escape(r['summary'][:110])}...\n\n"

    back_button = {"inline_keyboard": [[{"text": "⬅️ Back to Main Menu", "callback_data": "menu_main"}]]}
    send_tg_message(chat_id, msg, reply_markup=back_button)


def handle_velocity(chat_id: Any):
    """Sends trending pre-viral topics."""
    trends = compute_trend_velocity()[:6]
    msg = "📈 <b>PRE-VIRAL MOMENTUM RADAR</b>\n───────────────\n\n"
    msg += "Topics exhibiting exponential mention acceleration across developer wires before mainstream media saturation:\n\n"
    for t in trends:
        msg += f"• <b>{t['keyword']}</b> — {t['status']} (<code>{t['velocity_ratio']}x speedup</code>)\n"

    back_button = {"inline_keyboard": [[{"text": "⬅️ Back to Main Menu", "callback_data": "menu_main"}]]}
    send_tg_message(chat_id, msg, reply_markup=back_button)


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
    back_button = {"inline_keyboard": [[{"text": "⬅️ Back to Main Menu", "callback_data": "menu_main"}]]}
    send_tg_message(chat_id, msg, reply_markup=back_button)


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
    back_button = {"inline_keyboard": [[{"text": "⬅️ Back to Main Menu", "callback_data": "menu_main"}]]}
    send_tg_message(chat_id, msg, reply_markup=back_button)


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
    # Deliver to Admin Channel
    if TELEGRAM_ADMIN_CHAT_ID:
        send_tg_message(TELEGRAM_ADMIN_CHAT_ID, admin_alert)

    # Acknowledge to user
    ack_msg = (
        "✅ <b>Message Received!</b>\n\n"
        "Your inquiry has been forwarded directly to our desk. "
        "A team member will review it shortly. Thank you!"
    )
    send_tg_message(sender_chat_id, ack_msg)


def run_bot_service():
    """
    Continuous long-polling listener for @extrovertNerd_news_bot.
    Runs silently in the background, listening for /start, /today, /support,
    and interactive button callbacks.
    """
    print(f"\n🤖 ExtrovertNerd Interactive Bot Service Started!")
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

                # 1. Handle Inline Button Clicks (Callbacks)
                if "callback_query" in update:
                    cb = update["callback_query"]
                    cb_id = cb["id"]
                    cb_data = cb.get("data", "")
                    sender_id = cb["from"]["id"]
                    answer_callback_query(cb_id)

                    if cb_data == "menu_top10":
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
                    elif cb_data == "menu_support":
                        handle_support_info(sender_id)
                    elif cb_data == "menu_main":
                        handle_start(sender_id, cb["from"].get("first_name", "Nerd"))
                    continue

                # 2. Handle Text Messages and Commands
                if "message" in update:
                    msg = update["message"]
                    chat_id = msg["chat"]["id"]
                    text = msg.get("text", "").strip()
                    user = msg.get("from", {})
                    user_first = user.get("first_name", "Nerd")
                    username = user.get("username", "")

                    if text.startswith("/start"):
                        handle_start(chat_id, user_first)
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
