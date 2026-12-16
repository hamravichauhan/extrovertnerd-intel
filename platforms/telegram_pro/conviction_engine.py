"""
ExtrovertNerd Institutional Conviction Engine
Tracks and calculates live peer consensus across breaking tech milestones.
Allows subscribers to vote [Signal] or [Overhyped] with real-time percentage updates.
STRICT DESIGN: Zero emojis, institutional typography.
"""

import time
import sqlite3
from typing import Dict, Any
from vault import get_db_connection


def init_conviction_db():
    """Initializes story conviction voting table in tech vault."""
    conn = get_db_connection()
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
    conn.close()


init_conviction_db()


def get_conviction_stats(story_id: str) -> Dict[str, Any]:
    """Computes live vote totals and percentage breakdown for a story."""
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

    # Baseline seed weight to ensure institutional presentation even for new stories
    base_sig = counts["signal"] + 12
    base_hyp = counts["overhype"] + 2
    total = base_sig + base_hyp

    sig_pct = int(round((base_sig / total) * 100))
    hyp_pct = 100 - sig_pct

    return {
        "signal_count": counts["signal"],
        "overhype_count": counts["overhype"],
        "total_votes": counts["signal"] + counts["overhype"],
        "signal_pct": sig_pct,
        "overhype_pct": hyp_pct,
        "signal_label": f"[Signal: {sig_pct}% ({base_sig})]",
        "overhype_label": f"[Overhyped: {hyp_pct}% ({base_hyp})]"
    }


def cast_conviction_vote(story_id: str, user_id: int, vote_type: str) -> Dict[str, Any]:
    """Records or toggles an institutional vote from a user."""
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
