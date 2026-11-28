"""
ExtrovertNerd Legacy Pulse Handlers Backup
Archived on 2026-11-28 for future reference and backward compatibility.
Contains the original 9-button layout and pure virality score querying before the 5-sector de-cluttering upgrade.
"""

import os
import time
import html
import json
from typing import Any, Dict, List
from vault import get_db_connection


def legacy_handle_daily_briefing(chat_id: Any, send_msg_func, get_user_role_func=None, format_role_takeaway_func=None):
    """Original 9-button Morning Pulse implementation."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT * FROM stories
        ORDER BY virality_score DESC, harvested_at DESC LIMIT 5
    """)
    rows = cur.fetchall()
    conn.close()

    date_str = time.strftime("%A, %d %B %Y", time.gmtime())
    msg = (
        f"<b>EXTROVERTNERD MORNING PULSE (LEGACY)</b>\n"
        f"<i>{date_str}</i>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"Here are today's top 5 high-signal technology breakthroughs indexed by our autonomous vault:\n\n"
    )

    buttons = []
    num_tags = ["[1]", "[2]", "[3]", "[4]", "[5]"]
    u_role = "general"
    if get_user_role_func:
        try:
            u_role = get_user_role_func(int(chat_id))
        except Exception:
            u_role = "general"

    for idx, r in enumerate(rows):
        tag = num_tags[idx] if idx < len(num_tags) else f"[{idx+1}]"
        cat = r["category"]
        title = html.escape(r["title"])
        score = r["virality_score"]

        msg += f"{tag} <b>[{cat}]</b>\n"
        msg += f"<b>{title}</b>\n"
        if r["metrics"]:
            try:
                m_list = json.loads(r["metrics"]) if isinstance(r["metrics"], str) else r["metrics"]
                if m_list:
                    msg += f"    <code>{', '.join(m_list[:3])}</code>\n"
            except Exception:
                pass
        if format_role_takeaway_func and u_role and u_role != "general":
            msg += f"   <i>{html.escape(format_role_takeaway_func(dict(r), u_role)[:140])}</i>\n"
        msg += f"   <i>Signal: {score}/100 | {r['source']}</i>\n\n"

        buttons.append([{"text": f"{tag} Read: {title[:32]}...", "callback_data": f"page_top_{idx}_scan"}])

    buttons.append([
        {"text": "[Flip Through Deck]", "callback_data": "page_top_0_scan"},
        {"text": "[Podcast]", "callback_data": "menu_podcast"}
    ])
    buttons.append([
        {"text": "[Download PDF Dossier]", "callback_data": "download_pdf"},
        {"text": "[Main Menu]", "callback_data": "menu_main"}
    ])

    send_msg_func(chat_id, msg, reply_markup={"inline_keyboard": buttons})


def legacy_handle_paged_top_keyboard(page: int, total: int, perspective: str, sid: str, rx: Dict[str, int]) -> Dict[str, Any]:
    """Original 14-button 5-row keyboard for paged top stories deck."""
    prev_idx = page - 1 if page > 0 else total - 1
    next_idx = page + 1 if page < total - 1 else 0

    def p_btn(p_key, label):
        is_active = (p_key == perspective)
        tag = f"• {label} •" if is_active else label
        return {"text": tag, "callback_data": f"page_top_{page}_{p_key}"}

    return {
        "inline_keyboard": [
            [
                p_btn("scan", "[30s Scan]"),
                p_btn("deep", "[Deep Dive]"),
                p_btn("mkt", "[Market & VC]")
            ],
            [
                {"text": f"[Signal] ({rx.get('fire', 0)})", "callback_data": f"rx_fire_{sid[:12]}_{page}_{perspective}"},
                {"text": f"[Innovation] ({rx.get('bulb', 0)})", "callback_data": f"rx_bulb_{sid[:12]}_{page}_{perspective}"},
                {"text": f"[Overhype] ({rx.get('hype', 0)})", "callback_data": f"rx_hype_{sid[:12]}_{page}_{perspective}"}
            ],
            [
                {"text": "[Prev]", "callback_data": f"page_top_{prev_idx}_{perspective}"},
                {"text": f"{page + 1} of {total}", "callback_data": "noop"},
                {"text": "[Next]", "callback_data": f"page_top_{next_idx}_{perspective}"}
            ],
            [
                {"text": "[Audio 45s]", "callback_data": f"play_audio_{sid[:12]}"},
                {"text": "[Visual Card]", "callback_data": f"view_card_{sid[:12]}"},
                {"text": "[1-Tap Share]", "callback_data": f"menu_share_{sid[:12]}_{page}"},
                {"text": "[Bookmark]", "callback_data": f"bmk_{sid[:12]}"}
            ],
            [
                {"text": "[Morning Pulse]", "callback_data": "menu_briefing"},
                {"text": "[Main Menu]", "callback_data": "menu_main"}
            ]
        ]
    }
