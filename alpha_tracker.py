"""
ExtrovertNerd Pre-Viral Alpha & Investor Unit-Economics Telemetry
Tracks:
1. Pre-Viral Signal Alpha: timestamps when velocity.py flags an accelerating topic vs. mainstream confirmation.
2. Investor SaaS Metrics: active Pro subscribers, estimated MRR ($29/mo), Free-to-Pro conversion %, and churn %.
STRICT DESIGN: Zero emojis, 100% ExtrovertNerd branded.
"""

from datetime import datetime, timezone
from typing import Dict, Any, Optional
from vault import get_db_connection


def init_alpha_tables():
    """Initializes pre_viral_signals table in tech_vault.db."""
    conn = get_db_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS pre_viral_signals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            keyword TEXT NOT NULL,
            velocity_ratio REAL DEFAULT 1.0,
            flagged_at TEXT NOT NULL,
            mainstream_confirmed INTEGER DEFAULT 0,
            confirmed_at TEXT,
            lead_time_hours REAL
        );
    """)
    conn.commit()
    conn.close()


def record_pre_viral_signal(keyword: str, velocity_ratio: float) -> int:
    """Logs a pre-viral topic surge for historical alpha verification."""
    init_alpha_tables()
    clean_kw = keyword.strip().lower()
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = get_db_connection()
    cur = conn.execute("""
        INSERT INTO pre_viral_signals (keyword, velocity_ratio, flagged_at)
        VALUES (?, ?, ?)
    """, (clean_kw, float(velocity_ratio), now_iso))
    sig_id = cur.lastrowid
    conn.commit()
    conn.close()
    return int(sig_id)


def confirm_mainstream_pickup(keyword: str, lead_time_hours: Optional[float] = None) -> bool:
    """Marks the latest unconfirmed pre-viral signal for a keyword as confirmed by mainstream media."""
    init_alpha_tables()
    clean_kw = keyword.strip().lower()
    now_dt = datetime.now(timezone.utc)
    conn = get_db_connection()
    row = conn.execute("""
        SELECT id, flagged_at FROM pre_viral_signals
        WHERE keyword = ? AND mainstream_confirmed = 0
        ORDER BY id DESC LIMIT 1
    """, (clean_kw,)).fetchone()

    if not row:
        conn.close()
        return False

    sig_id, flagged_at = row[0], row[1]
    computed_lead = lead_time_hours
    if computed_lead is None:
        try:
            flagged_dt = datetime.fromisoformat(flagged_at.replace("Z", "+00:00"))
            computed_lead = round(max(0.0, (now_dt - flagged_dt).total_seconds() / 3600.0), 2)
        except Exception:
            computed_lead = 0.0

    conn.execute("""
        UPDATE pre_viral_signals
        SET mainstream_confirmed = 1, confirmed_at = ?, lead_time_hours = ?
        WHERE id = ?
    """, (now_dt.isoformat(), float(computed_lead), sig_id))
    conn.commit()
    conn.close()
    return True


def get_investor_metrics() -> Dict[str, Any]:
    """Computes blended SaaS unit economics and pre-viral alpha metrics."""
    init_alpha_tables()
    conn = get_db_connection()

    total_users = conn.execute("SELECT COUNT(*) FROM user_subscriptions").fetchone()[0]
    pro_active = conn.execute(
        "SELECT COUNT(*) FROM user_subscriptions WHERE tier IN ('pro', 'vip', 'enterprise') AND status = 'active'"
    ).fetchone()[0]
    cancelled_users = conn.execute(
        "SELECT COUNT(*) FROM user_subscriptions WHERE status = 'cancelled'"
    ).fetchone()[0]

    total_signals = conn.execute("SELECT COUNT(*) FROM pre_viral_signals").fetchone()[0]
    confirmed_signals = conn.execute(
        "SELECT COUNT(*) FROM pre_viral_signals WHERE mainstream_confirmed = 1"
    ).fetchone()[0]
    avg_lead = conn.execute(
        "SELECT AVG(lead_time_hours) FROM pre_viral_signals WHERE mainstream_confirmed = 1"
    ).fetchone()[0]

    attribution: Dict[str, int] = {}
    try:
        attr_rows = conn.execute("""
            SELECT COALESCE(NULLIF(acquisition_source, ''), 'direct') AS src, COUNT(*)
            FROM user_subscriptions
            WHERE tier IN ('pro', 'vip', 'enterprise') AND status = 'active'
            GROUP BY src
        """).fetchall()
        attribution = {str(r[0]): int(r[1]) for r in attr_rows}
    except Exception:
        attribution = {}
    conn.close()

    mrr_usd = round(pro_active * 29.0, 2)
    conversion_pct = round((pro_active / total_users) * 100.0, 2) if total_users > 0 else 0.0
    churn_denom = pro_active + cancelled_users
    churn_pct = round((cancelled_users / churn_denom) * 100.0, 2) if churn_denom > 0 else 0.0
    alpha_accuracy_pct = round((confirmed_signals / total_signals) * 100.0, 2) if total_signals > 0 else 0.0

    return {
        "mrr_usd": mrr_usd,
        "arr_run_rate_usd": round(mrr_usd * 12.0, 2),
        "total_users": total_users,
        "pro_active": pro_active,
        "cancelled_users": cancelled_users,
        "conversion_pct": conversion_pct,
        "churn_pct": churn_pct,
        "attribution_breakdown": attribution,
        "pre_viral_alpha": {
            "total_flagged": total_signals,
            "mainstream_confirmed": confirmed_signals,
            "accuracy_pct": alpha_accuracy_pct,
            "avg_lead_time_hours": round(float(avg_lead), 2) if avg_lead is not None else 0.0
        }
    }
