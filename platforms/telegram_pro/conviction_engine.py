"""
ExtrovertNerd Institutional Conviction Engine
Tracks and calculates live peer consensus across breaking tech milestones.
Allows subscribers to vote [Signal] or [Overhyped] with real-time percentage updates.
STRICT DESIGN: Zero emojis, institutional typography.
"""

import os
import time
import sqlite3
from typing import Dict, Any, Optional
from vault import get_db_connection

_CONV_INIT_DB_PATH: Optional[str] = None


def init_conviction_db():
    """Initializes story conviction voting table in tech vault."""
    global _CONV_INIT_DB_PATH
    import vault as _v
    cur_db = _v.DB_PATH
    if _CONV_INIT_DB_PATH == cur_db and os.path.exists(cur_db):
        return
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
        CREATE TABLE IF NOT EXISTS story_conviction_votes (
            story_id TEXT,
            user_id INTEGER,
            vote_type TEXT,
            voted_at TEXT,
            PRIMARY KEY (story_id, user_id)
        );
        """)
        conn.commit()
        _CONV_INIT_DB_PATH = cur_db
    finally:
        conn.close()


def get_conviction_stats(story_id: str) -> Dict[str, Any]:
    """Computes live vote totals and percentage breakdown for a story."""
    init_conviction_db()
    conn = get_db_connection()
    cur = conn.cursor()

    try:
        cur.execute("SELECT vote_type, COUNT(*) FROM story_conviction_votes WHERE story_id = ? GROUP BY vote_type", (story_id,))
        rows = cur.fetchall()
    except sqlite3.OperationalError:
        conn.close()
        init_conviction_db()
        conn = get_db_connection()
        rows = conn.execute("SELECT vote_type, COUNT(*) FROM story_conviction_votes WHERE story_id = ? GROUP BY vote_type", (story_id,)).fetchall()
    conn.close()

    counts = {"signal": 0, "overhype": 0}
    for vt, c in rows:
        if vt in counts:
            counts[vt] = c

    total_votes = counts["signal"] + counts["overhype"]
    if total_votes > 0:
        sig_pct = int(round((counts["signal"] / total_votes) * 100))
        hyp_pct = 100 - sig_pct
        sig_label = f"[Signal: {sig_pct}% ({counts['signal']})]"
        hyp_label = f"[Overhyped: {hyp_pct}% ({counts['overhype']})]"
    else:
        sig_pct = 0
        hyp_pct = 0
        sig_label = "[Vote Signal (0)]"
        hyp_label = "[Vote Overhyped (0)]"

    return {
        "signal_count": counts["signal"],
        "overhype_count": counts["overhype"],
        "total_votes": total_votes,
        "signal_pct": sig_pct,
        "overhype_pct": hyp_pct,
        "signal_label": sig_label,
        "overhype_label": hyp_label,
    }


def cast_conviction_vote(story_id: str, user_id: int, vote_type: str) -> Dict[str, Any]:
    """Records or toggles an institutional vote from a user."""
    init_conviction_db()
    conn = get_db_connection()
    cur = conn.cursor()

    cur.execute("SELECT vote_type FROM story_conviction_votes WHERE story_id = ? AND user_id = ?", (story_id, user_id))
    existing = cur.fetchone()

    now_iso = time.strftime("%Y-%m-%d %H:%M:%S")

    if existing and existing[0] == vote_type:
        # Toggle off
        cur.execute("DELETE FROM story_conviction_votes WHERE story_id = ? AND user_id = ?", (story_id, user_id))
    else:
        # Insert or update
        cur.execute("""
            INSERT OR REPLACE INTO story_conviction_votes (story_id, user_id, vote_type, voted_at)
            VALUES (?, ?, ?, ?)
        """, (story_id, user_id, vote_type, now_iso))

    conn.commit()
    conn.close()

    return get_conviction_stats(story_id)
