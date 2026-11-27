"""
ExtrovertNerd Institutional Subscription & Freemium Gatekeeper Engine
Manages multi-tier user entitlements:
- Free Tier: Public channel briefs, 3 daily interrogation queries, daily digests.
- Pro / VIP Tier: Bespoke Signal Pager, 1-Tap Executive PDF Dossiers, unlimited Q&A,
  30-Day Macro VC Flow reports, private VIP Master Wire, and high-frequency real-time push.
STRICT DESIGN: Zero emojis, institutional typography, 100% ExtrovertNerd branded.
"""

import os
import time
import secrets
import hashlib
import sqlite3
import requests
from datetime import datetime, timedelta, timezone
from typing import Dict, Any, Optional
from vault import get_db_connection


FREE_DAILY_QUERY_LIMIT = 3
PRO_STARS_PRICE = 500  # 500 Telegram Stars (~$29/mo)


def init_subscription_db():
    """Initializes user subscriptions and quota tracking in tech vault."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
    CREATE TABLE IF NOT EXISTS user_subscriptions (
        user_id INTEGER PRIMARY KEY,
        username TEXT,
        tier TEXT DEFAULT 'free',
        status TEXT DEFAULT 'active',
        stars_invoice_id TEXT,
        stripe_customer_id TEXT,
        queries_used_today INTEGER DEFAULT 0,
        last_query_date TEXT,
        expires_at TEXT,
        created_at TEXT,
        acquisition_source TEXT DEFAULT 'direct'
    );
    """)
    try:
        cur.execute("ALTER TABLE user_subscriptions ADD COLUMN acquisition_source TEXT DEFAULT 'direct';")
    except sqlite3.OperationalError:
        pass
    conn.commit()
    conn.close()


init_subscription_db()


def get_user_subscription(user_id: int) -> Dict[str, Any]:
    """Retrieves current subscription status and daily usage quota."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT tier, status, queries_used_today, last_query_date, expires_at, created_at
        FROM user_subscriptions WHERE user_id = ?
    """, (user_id,))
    row = cur.fetchone()
    conn.close()

    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    if not row:
        return {
            "user_id": user_id,
            "tier": "free",
            "status": "active",
            "queries_used_today": 0,
            "last_query_date": today_str,
            "expires_at": None,
            "is_pro": False,
            "is_ultra": False
        }

    tier = row[0]
    status = row[1]
    queries = row[2]
    last_date = row[3]
    expires_at = row[4]

    # Reset daily queries counter if new day
    if last_date != today_str:
        queries = 0

    # Check expiration for paid tiers (fail-closed if status != active or date invalid)
    is_pro = tier in ["pro", "ultra", "vip", "enterprise"] and status == "active"
    is_ultra = tier in ["ultra", "vip", "enterprise"] and status == "active"
    if is_pro and expires_at:
        try:
            try:
                exp_dt = datetime.strptime(expires_at, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
            except ValueError:
                exp_dt = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
                if exp_dt.tzinfo is None:
                    exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) > exp_dt:
                tier = "free"
                is_pro = False
                is_ultra = False
        except Exception:
            tier = "free"
            is_pro = False
            is_ultra = False

    return {
        "user_id": user_id,
        "tier": tier,
        "status": status,
        "queries_used_today": queries,
        "last_query_date": today_str,
        "expires_at": expires_at,
        "is_pro": is_pro,
        "is_ultra": is_ultra
    }


def set_user_subscription(
    user_id: int,
    tier: str = "pro",
    duration_days: int = 30,
    payment_id: str = "",
    username: str = ""
) -> Dict[str, Any]:
    """Elevates user to paid tier and provisions expiration date."""
    conn = get_db_connection()
    cur = conn.cursor()

    now = datetime.now(timezone.utc)
    now_str = now.strftime("%Y-%m-%d %H:%M:%S")
    exp_dt = now + timedelta(days=duration_days)
    exp_str = exp_dt.strftime("%Y-%m-%d %H:%M:%S")
    today_str = now.strftime("%Y-%m-%d")

    cur.execute("""
        INSERT INTO user_subscriptions (user_id, username, tier, status, stars_invoice_id, queries_used_today, last_query_date, expires_at, created_at)
        VALUES (?, ?, ?, 'active', ?, 0, ?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            tier = excluded.tier,
            status = 'active',
            stars_invoice_id = excluded.stars_invoice_id,
            expires_at = excluded.expires_at,
            username = COALESCE(excluded.username, user_subscriptions.username)
    """, (user_id, username, tier, payment_id, today_str, exp_str, now_str))

    conn.commit()
    conn.close()

    return get_user_subscription(user_id)


def derive_web_user_id(email: str) -> int:
    """Derives a deterministic non-Telegram user_id for web-only Stripe subscribers."""
    digest = hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()
    return 9000000000000 + (int(digest[:12], 16) % 1000000000000)


def activate_stripe_subscription(
    user_id: Optional[int],
    email: str,
    stripe_customer_id: str,
    stripe_subscription_id: str = "",
    duration_days: int = 30,
    acquisition_source: str = "direct",
    tier: str = "pro",
) -> Dict[str, Any]:
    """Elevates a user to Pro or Ultra tier in user_subscriptions upon Stripe checkout completion."""
    init_subscription_db()
    target_uid = int(user_id) if user_id else derive_web_user_id(email)
    conn = get_db_connection()
    cur = conn.cursor()

    now = datetime.now(timezone.utc)
    now_str = now.strftime("%Y-%m-%d %H:%M:%S")
    exp_str = (now + timedelta(days=duration_days)).strftime("%Y-%m-%d %H:%M:%S")
    today_str = now.strftime("%Y-%m-%d")
    label = email.strip().lower() if email else f"stripe_{stripe_customer_id}"
    clean_src = (acquisition_source or "direct").strip().lower()[:40]
    clean_tier = tier.strip().lower() if tier and tier.strip().lower() in ("pro", "ultra", "vip") else "pro"

    cur.execute("""
        INSERT INTO user_subscriptions (
            user_id, username, tier, status, stars_invoice_id, stripe_customer_id,
            queries_used_today, last_query_date, expires_at, created_at, acquisition_source
        )
        VALUES (?, ?, ?, 'active', ?, ?, 0, ?, ?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            tier = excluded.tier,
            status = 'active',
            stripe_customer_id = excluded.stripe_customer_id,
            stars_invoice_id = COALESCE(NULLIF(excluded.stars_invoice_id, ''), user_subscriptions.stars_invoice_id),
            expires_at = excluded.expires_at,
            username = COALESCE(NULLIF(excluded.username, ''), user_subscriptions.username),
            acquisition_source = COALESCE(NULLIF(excluded.acquisition_source, ''), user_subscriptions.acquisition_source)
    """, (target_uid, label, clean_tier, stripe_subscription_id, stripe_customer_id, today_str, exp_str, now_str, clean_src))

    conn.commit()
    conn.close()
    return get_user_subscription(target_uid)


def deactivate_stripe_subscription(stripe_customer_id: str) -> bool:
    """Downgrades a Stripe subscriber back to free tier when subscription is cancelled."""
    if not stripe_customer_id:
        return False
    init_subscription_db()
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        UPDATE user_subscriptions
        SET tier = 'free', status = 'cancelled'
        WHERE stripe_customer_id = ?
    """, (stripe_customer_id,))
    changed = cur.rowcount > 0
    conn.commit()
    conn.close()
    return changed


def get_subscription_by_email_or_customer(
    email: str = "",
    stripe_customer_id: str = ""
) -> Optional[Dict[str, Any]]:
    """Looks up a subscriber record by Stripe customer ID or email/username."""
    init_subscription_db()
    conn = get_db_connection()
    cur = conn.cursor()
    row = None
    if stripe_customer_id:
        cur.execute("SELECT user_id FROM user_subscriptions WHERE stripe_customer_id = ? LIMIT 1", (stripe_customer_id,))
        row = cur.fetchone()
    if not row and email:
        clean_email = email.strip().lower()
        cur.execute("SELECT user_id FROM user_subscriptions WHERE LOWER(username) = ? LIMIT 1", (clean_email,))
        row = cur.fetchone()
    conn.close()
    if row:
        return get_user_subscription(int(row[0]))
    if email:
        return get_user_subscription(derive_web_user_id(email))
    return None


def provision_vip_telegram_access(telegram_user_id: int) -> Dict[str, Any]:
    """
    Mints a single-use Telegram VIP Master Channel invite link (member_limit=1)
    and sends a zero-emoji welcome DM to the subscriber when credentials are configured.
    """
    bot_token = (os.getenv("TELEGRAM_PRO_BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN", "")).strip()
    vip_channel_id = (os.getenv("TELEGRAM_VIP_CHANNEL_ID") or os.getenv("TELEGRAM_CHAT_ID", "")).strip()
    if not vip_channel_id:
        try:
            from platforms.telegram_pro.config import NICHE_CATALOG
            vip_channel_id = str(NICHE_CATALOG.get("ALL_ACCESS", {}).get("channel_id", "")).strip()
        except Exception:
            vip_channel_id = ""

    if not bot_token or not vip_channel_id or not telegram_user_id:
        return {"provisioned": False, "reason": "Telegram VIP credentials not configured."}

    api_base = f"https://api.telegram.org/bot{bot_token}"
    invite_link = ""
    try:
        inv_res = requests.post(
            f"{api_base}/createChatInviteLink",
            json={"chat_id": vip_channel_id, "member_limit": 1, "name": f"VIP_{telegram_user_id}"},
            timeout=10
        )
        if inv_res.status_code == 200 and inv_res.json().get("ok"):
            invite_link = inv_res.json().get("result", {}).get("invite_link", "")
    except Exception as e:
        return {"provisioned": False, "error": str(e)}

    welcome_text = (
        "[EXTROVERTNERD PRO ACTIVATED]\n"
        "Your Stripe subscription is active for 30 days.\n\n"
        "Unlocked Capabilities:\n"
        "- Unlimited /ask context interrogation\n"
        "- 1-Tap 2-Page Executive PDF Dossiers (/pdf)\n"
        "- Bespoke Signal Threshold Pager (/pager)\n"
        "- 30-Day Macro Trajectories (/analyze <sector> month)\n"
    )
    if invite_link:
        welcome_text += f"\nSingle-Use VIP Master Wire Invite:\n{invite_link}\n"

    try:
        requests.post(
            f"{api_base}/sendMessage",
            json={"chat_id": telegram_user_id, "text": welcome_text},
            timeout=10
        )
    except Exception:
        pass

    return {"provisioned": bool(invite_link), "invite_link": invite_link}


def generate_telegram_link_code(email: str) -> str:
    """Generates a 15-minute single-use verification code for linking Telegram to a web Pro account."""
    clean_email = email.strip().lower()
    if not clean_email or "@" not in clean_email:
        raise ValueError("Valid email address required.")
    init_subscription_db()
    code = secrets.token_hex(3).upper()
    exp_ts = int(time.time()) + 900
    conn = get_db_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS telegram_link_codes (
            code TEXT PRIMARY KEY,
            email TEXT NOT NULL,
            expires_at INTEGER NOT NULL,
            used INTEGER DEFAULT 0
        );
    """)
    conn.execute(
        "INSERT OR REPLACE INTO telegram_link_codes (code, email, expires_at, used) VALUES (?, ?, ?, 0)",
        (code, clean_email, exp_ts)
    )
    conn.commit()
    conn.close()
    return code


def link_telegram_to_email(telegram_user_id: int, email: str, link_code: str = "") -> Dict[str, Any]:
    """
    Links a Telegram user_id to an existing web/Stripe Pro subscription by email.
    Requires a valid single-use link_code to prevent account takeover & enforces 1-to-1 binding.
    """
    clean_email = email.strip().lower()
    clean_code = link_code.strip().upper()
    if not clean_email or "@" not in clean_email:
        return {"linked": False, "is_pro": False, "reason": "Invalid email address."}
    if not clean_code:
        return {
            "linked": False,
            "is_pro": False,
            "reason": "Verification code required. Generate one from the Web Portal (/api/v1/portal/telegram-link-code) and run /link_email <email> <code>."
        }

    init_subscription_db()
    conn = get_db_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS telegram_link_codes (
            code TEXT PRIMARY KEY,
            email TEXT NOT NULL,
            expires_at INTEGER NOT NULL,
            used INTEGER DEFAULT 0
        );
    """)
    code_row = conn.execute(
        "SELECT email, expires_at, used FROM telegram_link_codes WHERE code = ?",
        (clean_code,)
    ).fetchone()
    if not code_row or code_row[0] != clean_email or int(code_row[2]) != 0 or int(code_row[1]) < int(time.time()):
        conn.close()
        return {"linked": False, "is_pro": False, "reason": "Invalid, expired, or already-used verification code."}

    web_sub = get_subscription_by_email_or_customer(email=clean_email)
    if not web_sub or not web_sub.get("is_pro"):
        conn.close()
        return {
            "linked": False,
            "is_pro": False,
            "reason": f"No active Pro subscription found for {clean_email}."
        }

    # Mark code as used & enforce 1-to-1 Telegram binding (revoke any prior Telegram ID linked to this email)
    conn.execute("UPDATE telegram_link_codes SET used = 1 WHERE code = ?", (clean_code,))
    conn.execute(
        "UPDATE user_subscriptions SET tier = 'free', status = 'unlinked' WHERE LOWER(username) = ? AND user_id != ? AND user_id < 9000000000000",
        (clean_email, telegram_user_id)
    )

    row = conn.execute(
        "SELECT stripe_customer_id, stars_invoice_id, expires_at FROM user_subscriptions WHERE user_id = ?",
        (web_sub["user_id"],)
    ).fetchone()
    stripe_cust = row[0] if row else ""
    invoice_id = row[1] if row else ""
    expires_at = row[2] if row else web_sub.get("expires_at")

    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    conn.execute("""
        INSERT INTO user_subscriptions (
            user_id, username, tier, status, stars_invoice_id, stripe_customer_id,
            queries_used_today, last_query_date, expires_at, created_at
        )
        VALUES (?, ?, 'pro', 'active', ?, ?, 0, ?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            tier = 'pro',
            status = 'active',
            stripe_customer_id = COALESCE(NULLIF(excluded.stripe_customer_id, ''), user_subscriptions.stripe_customer_id),
            stars_invoice_id = COALESCE(NULLIF(excluded.stars_invoice_id, ''), user_subscriptions.stars_invoice_id),
            expires_at = excluded.expires_at,
            username = excluded.username
    """, (telegram_user_id, clean_email, invoice_id, stripe_cust, today_str, expires_at, now_str))
    conn.commit()
    conn.close()

    return {"linked": True, "is_pro": True, "email": clean_email, "expires_at": expires_at}


def increment_user_query_count(user_id: int) -> int:
    """Increments the daily query usage count for interrogation."""
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    sub = get_user_subscription(user_id)
    new_count = sub["queries_used_today"] + 1

    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO user_subscriptions (user_id, tier, status, queries_used_today, last_query_date, created_at)
        VALUES (?, 'free', 'active', ?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            queries_used_today = excluded.queries_used_today,
            last_query_date = excluded.last_query_date
    """, (user_id, new_count, today_str, time.strftime("%Y-%m-%d %H:%M:%S")))
    conn.commit()
    conn.close()

    return new_count


def check_feature_access(user_id: int, feature: str) -> Dict[str, Any]:
    """
    Validates entitlement access for a requested institutional feature:
    - 'pager': Pro / VIP required.
    - 'pdf': Pro / VIP required.
    - 'ask': Free tier gets 3/day; Pro gets unlimited.
    - 'month_analysis': Pro / VIP required.
    - 'saga': Full saga requires Pro; Free gets Chapter 1 preview.
    """
    sub = get_user_subscription(user_id)
    tier = sub["tier"]
    is_pro = sub["is_pro"]

    if is_pro:
        return {
            "granted": True,
            "tier": tier,
            "feature": feature,
            "remaining_queries": "Unlimited",
            "reason": "Active Pro/VIP Subscriber"
        }

    # Free Tier Logic
    if feature in ["pager", "pdf", "month_analysis", "brief_me", "battlecard", "team_brief"]:
        return {
            "granted": False,
            "tier": "free",
            "feature": feature,
            "remaining_queries": 0,
            "reason": f"Institutional {feature.upper()} requires active ExtrovertNerd Pro subscription."
        }

    if feature == "ask":
        used = sub["queries_used_today"]
        remaining = max(0, FREE_DAILY_QUERY_LIMIT - used)
        if remaining > 0:
            return {
                "granted": True,
                "tier": "free",
                "feature": "ask",
                "remaining_queries": remaining,
                "reason": f"Free tier daily quota: {remaining}/{FREE_DAILY_QUERY_LIMIT} remaining."
            }
        else:
            return {
                "granted": False,
                "tier": "free",
                "feature": "ask",
                "remaining_queries": 0,
                "reason": f"Daily free interrogation quota exhausted ({FREE_DAILY_QUERY_LIMIT}/{FREE_DAILY_QUERY_LIMIT})."
            }

    # Default permissive for baseline features
    return {
        "granted": True,
        "tier": "free",
        "feature": feature,
        "remaining_queries": 0,
        "reason": "Public baseline feature."
    }


def format_paywall_card(feature_name: str, user_id: int) -> str:
    """Formats an institutional upsell card explaining Pro entitlements."""
    sub = get_user_subscription(user_id)
    msg = (
        f"<b>[EXTROVERTNERD PRO INTELLIGENCE ACCESS REQUIRED]</b>\n"
        f"Restricted Capability: <code>{feature_name}</code>\n"
        f"Account Status: Free Tier | Subscriber ID: <code>{user_id}</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"This capability is reserved exclusively for institutional subscribers on the <b>ExtrovertNerd Pro Wire</b>.\n\n"
        f"<b>PRO SUBSCRIBER PRIVILEGES:</b>\n"
        f"• <b>Bespoke Signal Pager:</b> Private DM alerts filtered by Deal Floor ($50M+) & CVSS (9.0+)\n"
        f"• <b>Executive PDF Memorandums:</b> 1-Tap 2-Page board-ready dossiers with audit hash\n"
        f"• <b>Unlimited Interrogation:</b> Context-anchored Q&A on any story in the tech vault\n"
        f"• <b>VIP Master Channel Access:</b> Unrestricted real-time flash wire\n"
        f"• <b>30-Day Macro Trajectories:</b> Venture capital flows, valuation multiples & leaderboards\n\n"
        f"<b>MEMBERSHIP TERMS:</b>\n"
        f"• Telegram Stars: <b>500 Stars / month</b> (Instant 1-Tap Activation)\n"
        f"• Card / Invoice: <b>$29.00 USD / month</b>\n\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<i>ExtrovertNerd Institutional Terminal</i>"
    )
    return msg


def build_paywall_keyboard(user_id: int) -> Dict[str, Any]:
    """Generates inline buttons for instant upgrade via Telegram Stars or Card."""
    portal_url = os.getenv("PUBLIC_PORTAL_URL", "https://extrovertnerd.com").rstrip("/")
    buttons = [
        [
            {"text": "[Upgrade: 500 Stars (1-Tap)]", "callback_data": "buy_vip_stars"},
            {"text": "[Web / Card ($29/mo)]", "url": f"{portal_url}/#pro-upgrade"}
        ],
        [
            {"text": "[Contact Institutional Sales]", "callback_data": "menu_support"},
            {"text": "[Back to Free Terminal]", "callback_data": "menu_main"}
        ]
    ]
    return {"inline_keyboard": buttons}
