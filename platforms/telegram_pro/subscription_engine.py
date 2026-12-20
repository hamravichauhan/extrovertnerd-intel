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
_SUB_INIT_DB_PATH: Optional[str] = None


def _ensure_stripe_events_table(conn) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS processed_stripe_events (
            event_id TEXT PRIMARY KEY,
            event_type TEXT,
            processed_at TEXT NOT NULL
        );
    """)


def _ensure_link_tables(conn) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS telegram_link_codes (
            code TEXT PRIMARY KEY,
            email TEXT NOT NULL,
            expires_at INTEGER NOT NULL,
            used INTEGER DEFAULT 0,
            failed_attempts INTEGER DEFAULT 0
        );
    """)
    try:
        conn.execute("ALTER TABLE telegram_link_codes ADD COLUMN failed_attempts INTEGER DEFAULT 0;")
    except sqlite3.OperationalError:
        pass
    conn.execute("""
        CREATE TABLE IF NOT EXISTS telegram_link_attempts (
            bucket TEXT PRIMARY KEY,
            failed_count INTEGER DEFAULT 0,
            window_start INTEGER NOT NULL
        );
    """)


def init_subscription_db():
    """Initializes user subscriptions and quota tracking in tech vault (cached once per DB path)."""
    global _SUB_INIT_DB_PATH
    import vault as _v
    cur_db = _v.DB_PATH
    if _SUB_INIT_DB_PATH == cur_db and os.path.exists(cur_db):
        return
    conn = get_db_connection()
    try:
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
        _ensure_link_tables(conn)
        _ensure_stripe_events_table(conn)
        conn.commit()
        _SUB_INIT_DB_PATH = cur_db
    finally:
        conn.close()


def get_user_subscription(user_id: int) -> Dict[str, Any]:
    """Retrieves current subscription status and daily usage quota."""
    init_subscription_db()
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
    init_subscription_db()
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


def record_stripe_event_if_new(event_id: str, event_type: str = "") -> bool:
    """Atomically records a Stripe event_id. Returns False if event_id was already processed."""
    clean_id = str(event_id or "").strip()
    if not clean_id:
        return True
    init_subscription_db()
    conn = get_db_connection()
    _ensure_stripe_events_table(conn)
    cur = conn.execute(
        "INSERT OR IGNORE INTO processed_stripe_events (event_id, event_type, processed_at) VALUES (?, ?, ?)",
        (clean_id, str(event_type or "")[:80], datetime.now(timezone.utc).isoformat()),
    )
    conn.commit()
    conn.close()
    return cur.rowcount == 1


def revoke_stripe_subscription(
    stripe_customer_id: str = "",
    email: str = "",
    telegram_user_id: Optional[int] = None,
    reason: str = "cancelled",
) -> Dict[str, Any]:
    """
    Revokes paid access across user_subscriptions (web + linked Telegram rows)
    AND revokes all active API keys belonging to affected owner email(s).
    """
    cust = str(stripe_customer_id or "").strip()
    clean_email = str(email or "").strip().lower()
    if not cust and not clean_email and not telegram_user_id:
        return {"deactivated": False, "rows_updated": 0, "keys_revoked": 0, "owners": []}

    init_subscription_db()
    conn = get_db_connection()
    where_clauses = []
    params = []
    if cust:
        where_clauses.append("stripe_customer_id = ?")
        params.append(cust)
    if clean_email:
        where_clauses.append("LOWER(username) = ?")
        params.append(clean_email)
    if telegram_user_id:
        where_clauses.append("user_id = ?")
        params.append(int(telegram_user_id))

    where_sql = " OR ".join(where_clauses)
    existing_rows = conn.execute(
        f"SELECT user_id, username FROM user_subscriptions WHERE {where_sql}",
        params,
    ).fetchall()

    owners = set()
    if clean_email:
        owners.add(clean_email)
    for r in existing_rows:
        uname = str(r[1] or "").strip().lower()
        if uname and "@" in uname:
            owners.add(uname)

    clean_status = str(reason or "cancelled").strip().lower()[:32] or "cancelled"
    cur = conn.execute(
        f"""
        UPDATE user_subscriptions
        SET tier = 'free', status = ?
        WHERE {where_sql}
        """,
        [clean_status, *params],
    )
    rows_updated = int(cur.rowcount or 0)
    conn.commit()
    conn.close()

    keys_revoked = 0
    if owners:
        try:
            from auth_manager import revoke_keys_by_owner
            for owner_email in owners:
                keys_revoked += revoke_keys_by_owner(owner_email, reason=f"stripe_{clean_status}")
        except Exception as exc:
            print(f"[SUBSCRIPTION] Key revocation notice: {exc}")

    # Remove cancelled/refunded real Telegram subscribers from VIP channels
    tg_kicked = 0
    tg_uids = {
        int(r[0]) for r in existing_rows
        if r and r[0] is not None and 0 < int(r[0]) < 9000000000000
    }
    if telegram_user_id and 0 < int(telegram_user_id) < 9000000000000:
        tg_uids.add(int(telegram_user_id))
    if tg_uids:
        try:
            from platforms.telegram_pro.config import NICHE_CATALOG
            from platforms.telegram_pro.churn_manager import revoke_channel_access
            seen_channels = {
                str(spec.get("channel_id") or "").strip()
                for spec in NICHE_CATALOG.values()
                if str(spec.get("channel_id") or "").strip()
            }
            for tg_uid in tg_uids:
                for ch_id in seen_channels:
                    if revoke_channel_access(ch_id, tg_uid):
                        tg_kicked += 1
        except Exception as exc:
            print(f"[SUBSCRIPTION] Telegram channel revocation notice: {exc}")

    return {
        "deactivated": rows_updated > 0 or keys_revoked > 0,
        "rows_updated": rows_updated,
        "keys_revoked": keys_revoked,
        "tg_channels_revoked": tg_kicked,
        "owners": sorted(owners),
    }


def deactivate_stripe_subscription(stripe_customer_id: str) -> bool:
    """Downgrades a Stripe subscriber back to free tier and revokes their API keys."""
    if not stripe_customer_id:
        return False
    res = revoke_stripe_subscription(stripe_customer_id=stripe_customer_id, reason="cancelled")
    return bool(res.get("deactivated"))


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
        cur.execute(
            """
            SELECT user_id FROM user_subscriptions
            WHERE LOWER(username) = ?
            ORDER BY CASE LOWER(COALESCE(tier, 'free'))
                WHEN 'enterprise' THEN 5
                WHEN 'admin' THEN 5
                WHEN 'ultra' THEN 4
                WHEN 'vip' THEN 4
                WHEN 'pro' THEN 3
                ELSE 1
            END DESC, user_id DESC
            LIMIT 1
            """,
            (clean_email,),
        )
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


LINK_CODE_TTL_SECONDS = 600
LINK_CODE_MAX_FAILED_ATTEMPTS = 5
LINK_CODE_LOCKOUT_SECONDS = 900


def _hash_link_code(code: str) -> str:
    return hashlib.sha256(str(code or "").strip().encode("utf-8")).hexdigest()


def generate_telegram_link_code(email: str, ttl_seconds: int = LINK_CODE_TTL_SECONDS) -> str:
    """
    Generates a 10-minute, high-entropy single-use verification code for linking Telegram
    to a web Pro account. Stores only its SHA-256 hash and invalidates older unused codes.
    """
    clean_email = email.strip().lower()
    if not clean_email or "@" not in clean_email:
        raise ValueError("Valid email address required.")
    init_subscription_db()
    code = secrets.token_urlsafe(16)
    code_hash = _hash_link_code(code)
    exp_ts = int(time.time()) + max(60, int(ttl_seconds))
    conn = get_db_connection()
    _ensure_link_tables(conn)
    conn.execute(
        "UPDATE telegram_link_codes SET used = 1, expires_at = 0 WHERE LOWER(email) = ? AND COALESCE(used, 0) = 0",
        (clean_email,),
    )
    conn.execute(
        "INSERT OR REPLACE INTO telegram_link_codes (code, email, expires_at, used, failed_attempts) VALUES (?, ?, ?, 0, 0)",
        (code_hash, clean_email, exp_ts)
    )
    conn.commit()
    conn.close()
    return code


def link_telegram_to_email(telegram_user_id: int, email: str, link_code: str = "") -> Dict[str, Any]:
    """
    Links a Telegram user_id to an existing web/Stripe Pro subscription by email.
    Requires a valid hashed single-use link_code and enforces brute-force attempt limits.
    """
    clean_email = email.strip().lower()
    clean_code = str(link_code or "").strip()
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
    _ensure_link_tables(conn)
    now_ts = int(time.time())

    # Enforce per-user and per-email brute-force lockout
    buckets = [f"tg:{int(telegram_user_id)}", f"email:{clean_email}"]
    for bkt in buckets:
        att = conn.execute(
            "SELECT failed_count, window_start FROM telegram_link_attempts WHERE bucket = ?",
            (bkt,),
        ).fetchone()
        if att and (now_ts - int(att[1])) < LINK_CODE_LOCKOUT_SECONDS and int(att[0]) >= LINK_CODE_MAX_FAILED_ATTEMPTS:
            conn.close()
            return {
                "linked": False,
                "is_pro": False,
                "reason": "Too many failed verification attempts. Wait 15 minutes and generate a new code."
            }

    code_hash = _hash_link_code(clean_code)
    code_row = conn.execute(
        "SELECT email, expires_at, used FROM telegram_link_codes WHERE code = ?",
        (code_hash,)
    ).fetchone()
    if not code_row or str(code_row[0]).lower() != clean_email or int(code_row[2]) != 0 or int(code_row[1]) < now_ts:
        for bkt in buckets:
            att = conn.execute(
                "SELECT failed_count, window_start FROM telegram_link_attempts WHERE bucket = ?",
                (bkt,),
            ).fetchone()
            if att and (now_ts - int(att[1])) < LINK_CODE_LOCKOUT_SECONDS:
                new_cnt = int(att[0]) + 1
                win_start = int(att[1])
            else:
                new_cnt = 1
                win_start = now_ts
            conn.execute(
                "INSERT OR REPLACE INTO telegram_link_attempts (bucket, failed_count, window_start) VALUES (?, ?, ?)",
                (bkt, new_cnt, win_start),
            )
            if new_cnt >= LINK_CODE_MAX_FAILED_ATTEMPTS:
                conn.execute(
                    "UPDATE telegram_link_codes SET used = 1, expires_at = 0 WHERE LOWER(email) = ? AND COALESCE(used, 0) = 0",
                    (clean_email,),
                )
        conn.execute(
            "UPDATE telegram_link_codes SET failed_attempts = COALESCE(failed_attempts, 0) + 1 WHERE LOWER(email) = ? AND COALESCE(used, 0) = 0",
            (clean_email,),
        )
        conn.commit()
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

    # Atomically claim code (single-use race guard), clear attempt counters & enforce 1-to-1 Telegram binding
    upd = conn.execute(
        "UPDATE telegram_link_codes SET used = 1, expires_at = 0 WHERE code = ? AND COALESCE(used, 0) = 0",
        (code_hash,),
    )
    if (upd.rowcount or 0) != 1:
        conn.rollback()
        conn.close()
        return {"linked": False, "is_pro": False, "reason": "Invalid, expired, or already-used verification code."}
    for bkt in buckets:
        conn.execute("DELETE FROM telegram_link_attempts WHERE bucket = ?", (bkt,))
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
    linked_tier = str(web_sub.get("tier") or "pro").strip().lower()
    if linked_tier not in ("pro", "ultra", "vip", "enterprise"):
        linked_tier = "pro"

    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    conn.execute("""
        INSERT INTO user_subscriptions (
            user_id, username, tier, status, stars_invoice_id, stripe_customer_id,
            queries_used_today, last_query_date, expires_at, created_at
        )
        VALUES (?, ?, ?, 'active', ?, ?, 0, ?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            tier = excluded.tier,
            status = 'active',
            stripe_customer_id = COALESCE(NULLIF(excluded.stripe_customer_id, ''), user_subscriptions.stripe_customer_id),
            stars_invoice_id = COALESCE(NULLIF(excluded.stars_invoice_id, ''), user_subscriptions.stars_invoice_id),
            expires_at = excluded.expires_at,
            username = excluded.username
    """, (telegram_user_id, clean_email, linked_tier, invoice_id, stripe_cust, today_str, expires_at, now_str))
    conn.commit()
    conn.close()

    return {"linked": True, "is_pro": True, "tier": linked_tier, "email": clean_email, "expires_at": expires_at}


def increment_user_query_count(user_id: int) -> int:
    """Atomically increments the daily query usage count for interrogation."""
    init_subscription_db()
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO user_subscriptions (user_id, tier, status, queries_used_today, last_query_date, created_at)
        VALUES (?, 'free', 'active', 1, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            queries_used_today = CASE
                WHEN COALESCE(user_subscriptions.last_query_date, '') = excluded.last_query_date
                THEN COALESCE(user_subscriptions.queries_used_today, 0) + 1
                ELSE 1
            END,
            last_query_date = excluded.last_query_date
    """, (user_id, today_str, time.strftime("%Y-%m-%d %H:%M:%S")))
    row = cur.execute("SELECT queries_used_today FROM user_subscriptions WHERE user_id = ?", (user_id,)).fetchone()
    conn.commit()
    conn.close()

    return int(row[0]) if row else 1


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
    portal_url = (os.getenv("PUBLIC_PORTAL_URL") or "https://extrovertnerd.ravichauhanbhai26.workers.dev").strip().rstrip("/")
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
