"""
ExtrovertNerd Unmatched Terminal Capabilities Engine
Free Tier Differentiators:
- /role <engineer|founder|investor>: Personalized takeaway lens
- /contrarian: High-virality vs. low-conviction (overhype) radar
- /recap: Weekly 60-second Story Arc catch-up digest
Pro Tier Differentiators:
- /brief_me <topic>: Cross-story synthesis executive research brief
- /battlecard <entity>: Live company/competitor dossier from tech_vault.db
- /team_brief <story_id>: 1-tap forwardable Slack/Email executive summary
STRICT DESIGN: Zero emojis, institutional typography, 100% ExtrovertNerd branded.
"""

import html
import json
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional
from vault import get_db_connection, search_stories_fts, list_recent_arcs
from platforms.telegram_pro.conviction_engine import get_conviction_stats

VALID_ROLES = ("engineer", "founder", "investor", "general")


def init_terminal_features_db():
    """Initializes user_roles table in tech_vault.db."""
    conn = get_db_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS user_roles (
            user_id INTEGER PRIMARY KEY,
            role TEXT DEFAULT 'general',
            updated_at TEXT
        );
    """)
    conn.commit()
    conn.close()


def set_user_role(user_id: int, role: str) -> str:
    clean_role = role.strip().lower()
    if clean_role not in VALID_ROLES:
        raise ValueError(f"Role must be one of: {', '.join(VALID_ROLES)}")
    init_terminal_features_db()
    conn = get_db_connection()
    conn.execute("""
        INSERT INTO user_roles (user_id, role, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            role = excluded.role,
            updated_at = excluded.updated_at
    """, (user_id, clean_role, datetime.now(timezone.utc).isoformat()))
    conn.commit()
    conn.close()
    return clean_role


def get_user_role(user_id: int) -> str:
    init_terminal_features_db()
    conn = get_db_connection()
    row = conn.execute("SELECT role FROM user_roles WHERE user_id = ?", (user_id,)).fetchone()
    conn.close()
    return str(row[0]) if row else "general"


def format_role_takeaway(story: Dict[str, Any], role: str) -> str:
    """Returns a role-specific takeaway from a story's executive_impact and why_it_matters."""
    impact = story.get("executive_impact") or {}
    if isinstance(impact, str):
        try:
            impact = json.loads(impact)
        except Exception:
            impact = {}

    why = str(story.get("why_it_matters") or story.get("summary") or "").strip()
    r_clean = role.strip().lower()
    if r_clean == "engineer":
        angle = impact.get("developer_engineer") or impact.get("engineering") or why
        label = "[ENGINEER LENS]"
    elif r_clean == "investor":
        angle = impact.get("business_investor") or impact.get("investor") or why
        label = "[INVESTOR LENS]"
    elif r_clean == "founder":
        angle = impact.get("founder_strategy") or impact.get("business_investor") or why
        label = "[FOUNDER LENS]"
    else:
        angle = why
        label = "[STRATEGIC LENS]"
    return f"{label} {angle}"


def format_contrarian_radar(limit: int = 5) -> str:
    """Surfaces high-virality stories sorted by community Overhype % to spot hype vs. signal."""
    conn = get_db_connection()
    rows = conn.execute("""
        SELECT id, title, category, virality_score, link
        FROM stories
        WHERE virality_score >= 70
        ORDER BY virality_score DESC, harvested_at DESC
        LIMIT 25
    """).fetchall()
    conn.close()

    candidates = []
    for r in rows:
        sid = str(r["id"])
        stats = get_conviction_stats(sid)
        overhype_pct = 100 - int(stats.get("signal_pct", 50)) if stats.get("total", 0) > 0 else 0
        candidates.append({
            "id": sid,
            "title": r["title"],
            "category": r["category"],
            "score": r["virality_score"],
            "link": r["link"],
            "signal_pct": stats.get("signal_pct", 0),
            "overhype_pct": overhype_pct,
            "votes": stats.get("total", 0)
        })

    # Prioritize stories with highest community overhype %, then highest virality
    candidates.sort(key=lambda x: (x["overhype_pct"], x["score"]), reverse=True)
    top = candidates[:limit]

    if not top:
        return "[CONTRARIAN RADAR]\nNo high-virality stories indexed yet."

    lines = [
        "<b>[EXTROVERTNERD CONTRARIAN &amp; CONSENSUS RADAR]</b>",
        "<i>High media virality vs. community conviction polling</i>",
        "━━━━━━━━━━━━━━━━━━━━━━",
        ""
    ]
    for i, c in enumerate(top, 1):
        from platforms.telegram_pro.config import safe_tg_href
        vote_str = f"Signal: {c['signal_pct']}% | Overhype: {c['overhype_pct']}% ({c['votes']} votes)" if c["votes"] > 0 else "Awaiting community votes"
        lines.append(f"<b>{i}. {html.escape(c['title'])}</b>")
        lines.append(f"   Media Virality: {c['score']}/100 | {vote_str}")
        s_href = safe_tg_href(c.get("link"))
        if s_href:
            lines.append(f"   <a href='{s_href}'>Source</a>")
        lines.append("")
    return "\n".join(lines)


def format_weekly_recap(limit: int = 3) -> str:
    """Builds a 60-second catch-up recap of the top developing Story Arcs and top signals."""
    arcs = list_recent_arcs(limit=limit)
    conn = get_db_connection()
    top_rows = conn.execute("""
        SELECT title, category, virality_score, why_it_matters
        FROM stories
        ORDER BY virality_score DESC, harvested_at DESC
        LIMIT 3
    """).fetchall()
    conn.close()

    lines = [
        "<b>[EXTROVERTNERD CATCH-ME-UP SAGA RECAP]</b>",
        "<i>Top developing multi-chapter narratives &amp; verified breakthroughs</i>",
        "━━━━━━━━━━━━━━━━━━━━━━",
        ""
    ]
    if arcs:
        lines.append("<b>DEVELOPING STORY ARCS:</b>")
        for a in arcs:
            lines.append(f"- <b>{html.escape(a.get('arc_title', ''))}</b> ({a.get('chapter_count', 1)} chapters)")
            for ch in a.get("timeline", [])[-2:]:
                lines.append(f"  [{ch.get('date', 'Recent')}] {html.escape(str(ch.get('title', ''))[:70])}")
        lines.append("")

    if top_rows:
        lines.append("<b>TOP VERIFIED SIGNALS:</b>")
        for r in top_rows:
            lines.append(f"- <b>{html.escape(r['title'])}</b> ({r['virality_score']}/100 | {html.escape(str(r['category']))})")
            if r["why_it_matters"]:
                lines.append(f"  Impact: {html.escape(str(r['why_it_matters'])[:120])}")
    return "\n".join(lines)


def generate_cross_story_brief(topic: str, limit: int = 6) -> Dict[str, Any]:
    """Synthesizes multiple matching stories in tech_vault.db into a single executive research brief."""
    clean_topic = topic.strip()
    matches = search_stories_fts(clean_topic, limit=limit)

    all_metrics: List[str] = []
    all_quotes: List[str] = []
    impacts: List[str] = []
    sources: List[Dict[str, Any]] = []

    for s in matches:
        m = s.get("metrics") or []
        if isinstance(m, str):
            try:
                m = json.loads(m)
            except Exception:
                m = []
        for item in m:
            if item not in all_metrics:
                all_metrics.append(str(item))

        q = s.get("key_quotes") or []
        if isinstance(q, str):
            try:
                q = json.loads(q)
            except Exception:
                q = []
        if q:
            all_quotes.append(str(q[0]))

        if s.get("why_it_matters"):
            impacts.append(str(s["why_it_matters"]))

        sources.append({
            "id": s.get("id"),
            "title": s.get("title"),
            "score": s.get("virality_score", 0),
            "source": s.get("source", "Wire"),
            "link": s.get("link", "")
        })

    return {
        "topic": clean_topic,
        "story_count": len(matches),
        "aggregated_metrics": all_metrics[:8],
        "key_impacts": impacts[:4],
        "executive_quotes": all_quotes[:3],
        "sources": sources
    }


def format_cross_story_brief_tg(topic: str, limit: int = 6) -> str:
    brief = generate_cross_story_brief(topic, limit=limit)
    if brief["story_count"] == 0:
        return f"<b>[RESEARCH BRIEF: {html.escape(topic)}]</b>\nNo matching records found in tech vault."

    lines = [
        f"<b>[EXTROVERTNERD CROSS-STORY RESEARCH BRIEF]</b>",
        f"<b>Topic:</b> <code>{html.escape(brief['topic'])}</code> | <b>Sources Synthesized:</b> {brief['story_count']}",
        "━━━━━━━━━━━━━━━━━━━━━━",
        ""
    ]
    from platforms.telegram_pro.config import safe_tg_href
    if brief["aggregated_metrics"]:
        lines.append(f"<b>QUANTITATIVE SIGNALS:</b> <code>{' | '.join(html.escape(str(m)) for m in brief['aggregated_metrics'][:6])}</code>\n")
    if brief["key_impacts"]:
        lines.append("<b>STRATEGIC SYNTHESIS:</b>")
        for imp in brief["key_impacts"][:3]:
            lines.append(f"- {html.escape(imp)}")
        lines.append("")
    if brief["executive_quotes"]:
        lines.append(f"<b>EXECUTIVE VOICE:</b>\n<i>\"{html.escape(brief['executive_quotes'][0])}\"</i>\n")
    lines.append("<b>PRIMARY CITATIONS:</b>")
    for src in brief["sources"][:4]:
        s_href = safe_tg_href(src.get("link"))
        if s_href:
            lines.append(f"- [{src['score']}/100] <a href='{s_href}'>{html.escape(str(src['title'])[:65])}</a>")
        else:
            lines.append(f"- [{src['score']}/100] {html.escape(str(src['title'])[:65])}")
    return "\n".join(lines)


def generate_entity_battlecard(entity: str, limit: int = 8) -> Dict[str, Any]:
    """Builds a live company/competitor intelligence battlecard from stories and story_arcs."""
    clean_ent = entity.strip()
    matches = search_stories_fts(clean_ent, limit=limit)

    conn = get_db_connection()
    arc_rows = conn.execute("""
        SELECT arc_id, arc_title, chapter_count, last_updated
        FROM story_arcs
        WHERE arc_title LIKE ? OR primary_entity LIKE ?
        ORDER BY last_updated DESC LIMIT 3
    """, (f"%{clean_ent}%", f"%{clean_ent}%")).fetchall()
    conn.close()

    scores = [int(s.get("virality_score", 0)) for s in matches]
    avg_score = round(sum(scores) / len(scores), 1) if scores else 0.0

    metrics: List[str] = []
    quotes: List[str] = []
    timeline: List[Dict[str, Any]] = []
    for s in matches:
        m = s.get("metrics") or []
        if isinstance(m, str):
            try:
                m = json.loads(m)
            except Exception:
                m = []
        for item in m:
            if item not in metrics:
                metrics.append(str(item))
        q = s.get("key_quotes") or []
        if isinstance(q, str):
            try:
                q = json.loads(q)
            except Exception:
                q = []
        if q:
            quotes.append(str(q[0]))
        timeline.append({
            "date": str(s.get("harvested_at", ""))[:10],
            "title": s.get("title", ""),
            "score": s.get("virality_score", 0),
            "link": s.get("link", "")
        })

    return {
        "entity": clean_ent,
        "signal_count": len(matches),
        "avg_virality_score": avg_score,
        "key_metrics": metrics[:8],
        "executive_quotes": quotes[:3],
        "active_arcs": [dict(a) for a in arc_rows],
        "recent_moves": timeline[:5]
    }


def format_entity_battlecard_tg(entity: str) -> str:
    bc = generate_entity_battlecard(entity)
    if bc["signal_count"] == 0:
        return f"<b>[BATTLECARD: {html.escape(entity)}]</b>\nNo intelligence records found for this entity."

    lines = [
        f"<b>[EXTROVERTNERD COMPETITOR BATTLECARD: {html.escape(bc['entity'].upper())}]</b>",
        f"Signals Indexed: <b>{bc['signal_count']}</b> | Avg Velocity Score: <b>{bc['avg_virality_score']}/100</b>",
        "━━━━━━━━━━━━━━━━━━━━━━",
        ""
    ]
    from platforms.telegram_pro.config import safe_tg_href
    if bc["key_metrics"]:
        lines.append(f"<b>EXTRACTED MILESTONES:</b>\n<code>{' | '.join(html.escape(str(m)) for m in bc['key_metrics'][:6])}</code>\n")
    if bc["active_arcs"]:
        lines.append("<b>ONGOING STORY ARCS:</b>")
        for a in bc["active_arcs"]:
            lines.append(f"- {html.escape(a['arc_title'])} ({a['chapter_count']} chapters)")
        lines.append("")
    if bc["executive_quotes"]:
        lines.append(f"<b>KEY QUOTE:</b>\n<i>\"{html.escape(bc['executive_quotes'][0])}\"</i>\n")
    lines.append("<b>RECENT MOVES:</b>")
    for mv in bc["recent_moves"]:
        m_href = safe_tg_href(mv.get("link"))
        if m_href:
            lines.append(f"- [{html.escape(str(mv['date']))}] ({mv['score']}/100) <a href='{m_href}'>{html.escape(mv['title'][:65])}</a>")
        else:
            lines.append(f"- [{html.escape(str(mv['date']))}] ({mv['score']}/100) {html.escape(mv['title'][:65])}")
    return "\n".join(lines)


def format_team_brief(story_id_prefix: str) -> Optional[str]:
    """Formats a 4-line forwardable Slack/Email executive summary for a story."""
    conn = get_db_connection()
    row = conn.execute(
        "SELECT * FROM stories WHERE id LIKE ? OR id = ? LIMIT 1",
        (f"{story_id_prefix}%", story_id_prefix)
    ).fetchone()
    conn.close()
    if not row:
        return None
    s = dict(row)
    metrics = s.get("metrics") or []
    if isinstance(metrics, str):
        try:
            metrics = json.loads(metrics)
        except Exception:
            metrics = []
    metric_line = " | ".join(str(m) for m in metrics[:3]) if metrics else "Verified signal"
    why = s.get("why_it_matters") or s.get("summary") or ""

    return (
        f"[EXTROVERTNERD TEAM BRIEF - READY TO FORWARD]\n"
        f"Headline: {html.escape(str(s.get('title', '')))}\n"
        f"Key Metrics: {html.escape(metric_line)}\n"
        f"Impact: {html.escape(str(why))}\n"
        f"Source: {html.escape(str(s.get('link', '')))}"
    )


def build_personalized_briefing_stories(user_id: int, limit: int = 5) -> List[Dict[str, Any]]:
    """Selects top stories matching the Pro user's /watch keywords and /pager thresholds."""
    from platforms.telegram_pro.threshold_pager import (
        story_matches_watchlist,
        story_matches_pager_filters
    )
    conn = get_db_connection()
    rows = conn.execute(
        "SELECT * FROM stories ORDER BY virality_score DESC, harvested_at DESC LIMIT 40"
    ).fetchall()
    conn.close()

    matched: List[Dict[str, Any]] = []
    fallback: List[Dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        if story_matches_watchlist(d, user_id) or story_matches_pager_filters(d, user_id):
            matched.append(d)
        else:
            fallback.append(d)

    selected = matched[:limit]
    if len(selected) < limit:
        selected.extend(fallback[: limit - len(selected)])
    return selected


def format_personalized_briefing_text(user_id: int, stories: List[Dict[str, Any]]) -> str:
    """Formats a zero-emoji personalized Pro briefing script/summary."""
    role = get_user_role(user_id)
    lines = [
        f"<b>[EXTROVERTNERD PERSONALIZED PRO BRIEFING]</b>",
        f"Role Lens: <code>{role.upper()}</code> | Signals: {len(stories)}",
        "━━━━━━━━━━━━━━━━━━━━━━",
        ""
    ]
    for i, s in enumerate(stories, 1):
        lines.append(f"<b>{i}. {html.escape(str(s.get('title', '')))}</b>")
        lines.append(f"   <i>{html.escape(str(s.get('category', 'TECH')))} | Score: {s.get('virality_score', 0)}/100</i>")
        if s.get("why_it_matters"):
            lines.append(f"   {html.escape(format_role_takeaway(s, role))}")
        lines.append("")
    return "\n".join(lines)
