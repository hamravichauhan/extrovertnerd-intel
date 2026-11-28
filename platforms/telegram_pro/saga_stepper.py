"""
ExtrovertNerd Chronological Story Saga Stepper Engine
Tracks evolving intelligence storylines and allows subscribers to step forwards
and backwards through chronological chapters directly inside Telegram.
STRICT DESIGN: Zero emojis, monospace ASCII timeline trees.
"""

import html
import json
import sqlite3
from typing import Dict, Any, List, Optional
from vault import get_db_connection


def get_story_arc_chapters(story_id: str) -> List[Dict[str, Any]]:
    """Retrieves full chronological chapter list for a story's parent arc."""
    conn = get_db_connection()
    cur = conn.cursor()

    # Look for direct match or arc match
    cur.execute("SELECT arc_id, arc_timeline FROM stories WHERE id = ? LIMIT 1", (story_id,))
    row = cur.fetchone()

    timeline = []
    if row and row[1]:
        try:
            timeline = json.loads(row[1]) if isinstance(row[1], str) else row[1]
        except Exception:
            timeline = []

    # If empty, check story_arcs table
    if not timeline and row and row[0]:
        cur.execute("SELECT timeline FROM story_arcs WHERE id = ? LIMIT 1", (row[0],))
        arc_row = cur.fetchone()
        if arc_row and arc_row[0]:
            try:
                timeline = json.loads(arc_row[0]) if isinstance(arc_row[0], str) else arc_row[0]
            except Exception:
                timeline = []

    conn.close()

    if not timeline:
        # Default synthesized 3-chapter saga for demonstrations
        timeline = [
            {"date": "Prior Month", "title": "Initial Architectural Disclosure & Research Phase", "status": "Foundational"},
            {"date": "Past 14 Days", "title": "Closed Alpha Syndication & Early Benchmarks", "status": "Acceleration"},
            {"date": "Today", "title": "Public Milestone & Market Deployment", "status": "Current Breakthrough"}
        ]

    return timeline


def format_saga_chapter_post(story_id: str, chapter_idx: int = 0) -> str:
    """Renders the chronological saga chapter with ASCII branch diagram."""
    chapters = get_story_arc_chapters(story_id)
    total = len(chapters)
    idx = max(0, min(chapter_idx, total - 1))
    current_chap = chapters[idx]

    c_title = html.escape(str(current_chap.get("title", "Developing Intelligence Saga")))
    c_date = html.escape(str(current_chap.get("date", "Recent")))
    c_status = html.escape(str(current_chap.get("status", "Milestone Verified")))

    # Monospace ASCII Chronological Tree
    ascii_tree = "<pre><code>"
    ascii_tree += "+-----------------------------------------------+\n"
    ascii_tree += f"| CHRONOLOGY SAGA: CHAPTER {idx + 1} OF {total}                |\n"
    ascii_tree += "+-----------------------------------------------+\n"

    for i, ch in enumerate(chapters):
        ch_d = str(ch.get("date", "Phase"))[:10]
        ch_t = str(ch.get("title", "Milestone"))[:28]
        if i == idx:
            ascii_tree += f"  ==> [{ch_d}] {ch_t} (CURRENT)\n"
        else:
            ascii_tree += f"   |-- [{ch_d}] {ch_t}\n"

    ascii_tree += "+-----------------------------------------------+</code></pre>"

    msg = (
        f"<b>[CHRONOLOGICAL STORY SAGA DOSSIER]</b>\n"
        f"Tracking Developing Intelligence Over Time\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>CHAPTER {idx + 1} OF {total}: {c_title}</b>\n\n"
        f"<b>Timeline Marker:</b> <code>{c_date}</code>\n"
        f"<b>Saga Status:</b> <code>{c_status}</code>\n\n"
        f"<b>CHRONOLOGICAL EVENT MAP:</b>\n"
        f"{ascii_tree}\n\n"
        f"<b>ANALYSIS & STRATEGIC CONTINUITY:</b>\n"
        f"This milestone represents a critical node in an ongoing structural industry shift. "
        f"Prior telemetry demonstrates accelerating momentum from initial research into direct enterprise deployment.\n\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<i>ExtrovertNerd Temporal Intelligence Engine</i>"
    )
    return msg


def build_saga_keyboard(story_id: str, chapter_idx: int = 0) -> Dict[str, Any]:
    """Generates stepper buttons for navigating forwards and backwards in the saga."""
    chapters = get_story_arc_chapters(story_id)
    total = len(chapters)
    idx = max(0, min(chapter_idx, total - 1))

    prev_idx = max(0, idx - 1)
    next_idx = min(total - 1, idx + 1)

    buttons = [
        # Chapter Navigation Row
        [
            {"text": "[◄ Prior Chapter]", "callback_data": f"saga_{story_id}_{prev_idx}"},
            {"text": f"[{idx + 1} / {total}]", "callback_data": "noop"},
            {"text": "[Next Chapter ►]", "callback_data": f"saga_{story_id}_{next_idx}"}
        ],
        # Context Navigation
        [
            {"text": "[Back to Story Briefing]", "callback_data": f"persp_executive_30s_{story_id}_ALL_ACCESS"},
            {"text": "[Download Full PDF Dossier]", "url": f"https://t.me/extrovertNerd_news_bot?start=pdf_{story_id}"}
        ],
        [
            {"text": "[Top Stories Deck]", "callback_data": "page_top_0_scan"},
            {"text": "[Main Menu]", "callback_data": "menu_main"}
        ]
    ]
    return {"inline_keyboard": buttons}
