import os
import time
import requests
from datetime import datetime, timezone
from typing import Dict, Any, Optional
from platforms.telegram_pro.config import TELEGRAM_PRO_BOT_TOKEN, NICHE_CATALOG
from platforms.telegram_pro.database import create_subscription, get_active_user_subscription
from security import mask_secret

TELEGRAM_API_BASE = "https://api.telegram.org/bot"


def send_bot_message(chat_id: int, text: str, reply_markup: Optional[Dict] = None) -> bool:
    if not TELEGRAM_PRO_BOT_TOKEN:
        print("[!] TELEGRAM_PRO_BOT_TOKEN is not configured.")
        return False

    url = f"{TELEGRAM_API_BASE}{TELEGRAM_PRO_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML"
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup

    try:
        res = requests.post(url, json=payload, timeout=8)
        return res.status_code == 200
    except Exception as e:
        print(f"[-] Bot message error: {e}")
        return False


def create_single_use_invite_link(channel_id: str, expire_seconds: int = 1800) -> Optional[str]:
    """
    Generates a secure, single-use, expiring invite link for a private channel.
    member_limit=1 prevents link sharing or unauthorized forwarding.
    """
    if not TELEGRAM_PRO_BOT_TOKEN or not channel_id:
        return None

    url = f"{TELEGRAM_API_BASE}{TELEGRAM_PRO_BOT_TOKEN}/createChatInviteLink"
    now_ts = int(datetime.now(timezone.utc).timestamp())
    payload = {
        "chat_id": channel_id,
        "member_limit": 1,                     # Single-use link only!
        "expire_date": now_ts + expire_seconds # Valid for 30 minutes
    }

    try:
        res = requests.post(url, json=payload, timeout=8)
        if res.status_code == 200:
            data = res.json()
            return data.get("result", {}).get("invite_link")
        else:
            print(f"[-] Invite link error ({channel_id}): {res.text}")
    except Exception as e:
        print(f"[-] Invite link exception: {e}")
    return None


def get_niche_menu_markup() -> Dict[str, Any]:
    """Builds interactive inline keyboard with pricing for all technical niches."""
    buttons = []
    for key, info in NICHE_CATALOG.items():
        button_text = f"{info['title']} — ${info['price_usd']}/mo ({info['stars']} ⭐)"
        buttons.append([{"text": button_text, "callback_data": f"select_{key}"}])

    return {"inline_keyboard": buttons}


def handle_start_command(chat_id: int, username: str = ""):
    """Handles /start command: displays the niche subscription catalog."""
    welcome_text = (
        "⚡ <b>Welcome to ExtrovertNerd Pro Tech Intelligence</b>\n\n"
        "We monitor 400+ papers, repos, and CVE advisories daily across arXiv, "
        "Hugging Face, and Hacker News—delivering pre-viral breakthroughs directly to private channels.\n\n"
        "<b>Select a niche below to start your subscription:</b>"
    )
    markup = get_niche_menu_markup()
    send_bot_message(chat_id, welcome_text, reply_markup=markup)


def handle_niche_selection(chat_id: int, user_id: int, username: str, niche_key: str):
    """Processes niche selection and simulates/executes checkout."""
    niche = NICHE_CATALOG.get(niche_key)
    if not niche:
        send_bot_message(chat_id, "[-] Invalid niche selected.")
        return

    # Check if already subscribed
    active = get_active_user_subscription(user_id, niche_key)
    if active:
        send_bot_message(
            chat_id,
            f"[ACTIVE] You already have an active subscription to <b>{niche['title']}</b> (expires {active['expires_at'][:10]})."
        )
        return

    text = (
        f"<b>[Niche: {niche['title']}]</b>\n\n"
        f"{niche['description']}\n\n"
        f"<b>Price:</b> ${niche['price_usd']} / month ({niche['stars']} Telegram Stars)\n\n"
        "Click below to confirm payment and unlock your single-use private channel access:"
    )

    markup = {
        "inline_keyboard": [
            [{"text": f"[Pay with Stars ({niche['stars']} Stars)]", "callback_data": f"pay_stars_{niche_key}"}],
            [{"text": f"[Pay with Card (${niche['price_usd']}/mo)]", "callback_data": f"pay_card_{niche_key}"}],
            [{"text": "« Back to All Niches", "callback_data": "menu_back"}]
        ]
    }
    send_bot_message(chat_id, text, reply_markup=markup)


def complete_subscription_onboarding(user_id: int, username: str, niche_key: str, payment_ref: str):
    """
    Triggered upon successful payment.
    Generates single-use expiring invite link and sends it to the subscriber.
    """
    niche = NICHE_CATALOG.get(niche_key)
    if not niche:
        return

    channel_id = niche["channel_id"]
    invite_link = create_single_use_invite_link(channel_id) if channel_id else "https://t.me/your_fallback_channel"

    # Store encrypted record in database
    create_subscription(
        telegram_user_id=user_id,
        username=username,
        niche_key=niche_key,
        channel_id=channel_id or "pending_channel",
        days=30,
        payment_ref=payment_ref,
        invite_link=invite_link or ""
    )

    success_msg = (
        f"<b>[Payment Confirmed]</b>\n\n"
        f"Your 30-day access to <b>{niche['title']}</b> is now active.\n\n"
        f"<b>Your Private Single-Use Invite Link:</b>\n"
        f"{invite_link or 'https://t.me/your_channel'}\n\n"
        "<i>Note: This link is valid for 30 minutes and can only be used by you once. Do not forward it.</i>"
    )
    send_bot_message(user_id, success_msg)


def process_webhook_update(update: Dict[str, Any]):
    """Unified entry point for incoming Telegram updates via Webhook or Polling."""
    if "message" in update:
        msg = update["message"]
        chat_id = msg.get("chat", {}).get("id")
        user = msg.get("from", {})
        user_id = user.get("id")
        username = user.get("username", "")
        text = msg.get("text", "").strip()

        if text.startswith("/start"):
            handle_start_command(chat_id, username)

    elif "callback_query" in update:
        cb = update["callback_query"]
        cb_id = cb.get("id")
        data = cb.get("data", "")
        msg = cb.get("message", {})
        chat_id = msg.get("chat", {}).get("id")
        user = cb.get("from", {})
        user_id = user.get("id")
        username = user.get("username", "")

        if data.startswith("select_"):
            niche_key = data.replace("select_", "")
            handle_niche_selection(chat_id, user_id, username, niche_key)
        elif data.startswith("pay_stars_") or data.startswith("pay_card_"):
            niche_key = data.split("_", 2)[-1]
            # Demo simulated payment reference
            simulated_ref = f"txn_{int(time.time())}_{user_id}"
            complete_subscription_onboarding(user_id, username, niche_key, payment_ref=simulated_ref)
        elif data == "menu_back":
            handle_start_command(chat_id, username)


if __name__ == "__main__":
    print("Testing Bot Gateway Menu Markup...")
    menu = get_niche_menu_markup()
    print("Buttons configured:", len(menu["inline_keyboard"]))
    for b in menu["inline_keyboard"]:
        print("  -", b[0]["text"])
