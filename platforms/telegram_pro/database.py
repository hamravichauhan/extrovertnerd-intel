import sqlite3
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from vault import get_db_connection
from security import encrypt_data, decrypt_data


def init_pro_tables():
    """Initializes the secure subscriber tables in tech_vault.db."""
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS pro_subscriptions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        telegram_user_id INTEGER NOT NULL,
        username TEXT,
        niche_key TEXT NOT NULL,
        channel_id TEXT NOT NULL,
        status TEXT DEFAULT 'ACTIVE',
        started_at TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        encrypted_payment_ref TEXT,
        invite_link TEXT
    );
    """)

    cursor.execute("""
    CREATE INDEX IF NOT EXISTS idx_pro_user ON pro_subscriptions(telegram_user_id);
    """)
    cursor.execute("""
    CREATE INDEX IF NOT EXISTS idx_pro_status ON pro_subscriptions(status, expires_at);
    """)

    conn.commit()
    conn.close()


def create_subscription(
    telegram_user_id: int,
    username: str,
    niche_key: str,
    channel_id: str,
    days: int = 30,
    payment_ref: str = "",
    invite_link: str = ""
) -> int:
    """Stores an encrypted subscription record with automatic 30-day expiration."""
    init_pro_tables()
    conn = get_db_connection()
    cursor = conn.cursor()

    now = datetime.now()
    started_at = now.isoformat()
    expires_at = (now + timedelta(days=days)).isoformat()
    encrypted_ref = encrypt_data(payment_ref) if payment_ref else ""

    cursor.execute("""
        INSERT INTO pro_subscriptions (
            telegram_user_id, username, niche_key, channel_id,
            status, started_at, expires_at, encrypted_payment_ref, invite_link
        ) VALUES (?, ?, ?, ?, 'ACTIVE', ?, ?, ?, ?)
    """, (
        telegram_user_id, username, niche_key, channel_id,
        started_at, expires_at, encrypted_ref, invite_link
    ))

    sub_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return sub_id


def get_active_user_subscription(telegram_user_id: int, niche_key: str) -> Optional[Dict[str, Any]]:
    """Checks if a user currently has an active subscription to a given niche."""
    init_pro_tables()
    conn = get_db_connection()
    cursor = conn.cursor()
    now_iso = datetime.now().isoformat()

    cursor.execute("""
        SELECT * FROM pro_subscriptions
        WHERE telegram_user_id = ? AND niche_key = ? AND status = 'ACTIVE' AND expires_at > ?
        ORDER BY expires_at DESC LIMIT 1
    """, (telegram_user_id, niche_key, now_iso))

    row = cursor.fetchone()
    conn.close()
    if row:
        res = dict(row)
        if res.get("encrypted_payment_ref"):
            res["payment_ref"] = decrypt_data(res["encrypted_payment_ref"])
        return res
    return None


def get_expired_active_subscriptions() -> List[Dict[str, Any]]:
    """Finds all expired subscriptions that need access revocation."""
    init_pro_tables()
    conn = get_db_connection()
    cursor = conn.cursor()
    now_iso = datetime.now().isoformat()

    cursor.execute("""
        SELECT * FROM pro_subscriptions
        WHERE status = 'ACTIVE' AND expires_at <= ?
    """, (now_iso,))

    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return rows


def mark_subscription_expired(subscription_id: int):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE pro_subscriptions SET status = 'EXPIRED' WHERE id = ?", (subscription_id,))
    conn.commit()
    conn.close()


if __name__ == "__main__":
    init_pro_tables()
    print("Pro Subscription Database initialized and encrypted tables ready.")
