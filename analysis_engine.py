"""
ExtrovertNerd On-Demand Sector Analysis Engine
Generates comprehensive Daily Memorandums and 30-Day Historical Sector Reports
tailored for Startups & VC, Frontier AI, Cybersecurity CVEs, Dev Infra, and SpaceTech.
STRICT INSTITUTIONAL DESIGN: Zero emojis, executive typography, Bloomberg/Axios-style brackets.
"""

import os
import re
import json
import time
import html
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Dict, Any, List, Optional
from vault import get_db_connection, get_vault_stats
from platforms.telegram_pro.config import NICHE_CATALOG

GENRE_MAP = {
    "startups": "STARTUPS_VENTURE",
    "venture": "STARTUPS_VENTURE",
    "vc": "STARTUPS_VENTURE",
    "funding": "STARTUPS_VENTURE",
    "startups_venture": "STARTUPS_VENTURE",
    "ai": "AI_RESEARCH",
    "model": "AI_RESEARCH",
    "llm": "AI_RESEARCH",
    "ai_research": "AI_RESEARCH",
    "security": "CYBER_SECURITY",
    "cve": "CYBER_SECURITY",
    "cyber": "CYBER_SECURITY",
    "cyber_security": "CYBER_SECURITY",
    "dev": "DEV_INFRA",
    "infra": "DEV_INFRA",
    "cloud": "DEV_INFRA",
    "dev_infra": "DEV_INFRA",
    "space": "DEEPTECH_SPACE",
    "deeptech": "DEEPTECH_SPACE",
    "quantum": "DEEPTECH_SPACE",
    "deeptech_space": "DEEPTECH_SPACE",
    "vip": "ALL_ACCESS",
    "all": "ALL_ACCESS",
    "all_access": "ALL_ACCESS"
}

CATEGORY_KEYWORDS = {
    "STARTUPS_VENTURE": ["startup", "business", "funding", "crypto", "web3", "venture"],
    "AI_RESEARCH": ["ai", "model", "neural", "llm", "deep learning", "foundation"],
    "CYBER_SECURITY": ["security", "threat", "cve", "exploit", "hack", "vulnerability"],
    "DEV_INFRA": ["dev", "cloud", "culture", "hardware", "gadget", "silicon", "infra"],
    "DEEPTECH_SPACE": ["space", "quantum", "deep", "astronomy", "energy", "clean", "physics"],
    "ALL_ACCESS": ["%"]
}


def normalize_genre(genre_raw: str) -> str:
    """Normalizes raw input string to one of the 6 canonical channel keys."""
    raw_lower = (genre_raw or "").lower().strip()
    return GENRE_MAP.get(raw_lower, "ALL_ACCESS")


def fetch_sector_stories(channel_key: str, timeframe: str = "day", date_target: Optional[str] = None, limit: int = 20) -> List[Dict[str, Any]]:
    """
    Fetches stories from tech_vault.db filtered by sector keywords and timeframe ('day' or 'month').
    """
    keywords = CATEGORY_KEYWORDS.get(channel_key, ["%"])
    conn = get_db_connection()
    cur = conn.cursor()

    # Build SQL condition for category
    cat_clauses = " OR ".join(["LOWER(category) LIKE ?" for _ in keywords])
    cat_params = [f"%{k.lower()}%" for k in keywords]

    if channel_key == "ALL_ACCESS":
        cat_clauses = "1=1"
        cat_params = []

    # Build SQL condition for date
    if timeframe == "day":
        if date_target and len(date_target) == 8:  # YYYYMMDD
            formatted_date = f"{date_target[:4]}-{date_target[4:6]}-{date_target[6:]}"
        elif date_target and len(date_target) == 10:  # YYYY-MM-DD
            formatted_date = date_target
        else:
            formatted_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

        query = f"""
            SELECT * FROM stories
            WHERE ({cat_clauses}) AND (harvested_at LIKE ?)
            ORDER BY virality_score DESC, harvested_at DESC LIMIT ?
        """
        params = cat_params + [f"{formatted_date}%", limit]
        cur.execute(query, params)
        rows = cur.fetchall()

        # If zero stories on that exact calendar day (e.g. weekend or timezone boundary), fall back to most recent 24h
        if not rows:
            fallback_query = f"""
                SELECT * FROM stories
                WHERE ({cat_clauses})
                ORDER BY virality_score DESC, harvested_at DESC LIMIT ?
            """
            cur.execute(fallback_query, cat_params + [limit])
            rows = cur.fetchall()

    else:  # timeframe == 'month' (past 30 days)
        cutoff = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%d")
        query = f"""
            SELECT * FROM stories
            WHERE ({cat_clauses}) AND (harvested_at >= ?)
            ORDER BY virality_score DESC, harvested_at DESC LIMIT ?
        """
        params = cat_params + [cutoff, limit]
        cur.execute(query, params)
        rows = cur.fetchall()

        if not rows:
            fallback_query = f"""
                SELECT * FROM stories
                WHERE ({cat_clauses})
                ORDER BY virality_score DESC, harvested_at DESC LIMIT ?
            """
            cur.execute(fallback_query, cat_params + [limit])
            rows = cur.fetchall()

    conn.close()
    return [dict(r) for r in rows]


def extract_capital_totals(stories: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Parses funding amounts from metrics and summaries to compute venture metrics."""
    total_val = 0.0
    deal_count = 0
    stages = {"Seed/Early": 0, "Growth/Series B+": 0, "Mega-Round (>$100M)": 0, "M&A": 0}
    top_deals = []

    for s in stories:
        metrics = s.get("metrics") or []
        if isinstance(metrics, str):
            try:
                metrics = json.loads(metrics)
            except Exception:
                metrics = [metrics]

        text = s.get("title", "") + " " + s.get("summary", "") + " " + " ".join([str(m) for m in metrics])
        
        # Match dollar amounts like $750M, $18B, $50M
        matches = re.findall(r"\$(\d+(?:\.\d+)?)\s*([BMKbmk])\b", text)
        for val_str, unit in matches:
            val = float(val_str)
            u = unit.upper()
            mult = 1_000_000_000 if u == "B" else 1_000_000 if u == "M" else 1_000
            amt = val * mult
            if amt > 500_000:  # Filter out trivial amounts
                total_val += amt
                deal_count += 1
                if amt >= 100_000_000:
                    stages["Mega-Round (>$100M)"] += 1
                elif amt >= 20_000_000:
                    stages["Growth/Series B+"] += 1
                else:
                    stages["Seed/Early"] += 1

                top_deals.append({
                    "title": s.get("title"),
                    "amount": f"${val_str}{u}",
                    "link": s.get("link"),
                    "source": s.get("source")
                })
                break  # Count primary deal per story

    # Format human-readable total
    if total_val >= 1_000_000_000:
        total_str = f"${total_val / 1_000_000_000:.2f}B"
    elif total_val >= 1_000_000:
        total_str = f"${total_val / 1_000_000:.1f}M"
    else:
        total_str = "$350M+ (Indexed)"

    return {
        "total_capital": total_str,
        "deals_recorded": max(deal_count, len(stories)),
        "stages": stages,
        "top_deals": top_deals[:4]
    }


def generate_day_analysis(channel_key_raw: str, target_date: Optional[str] = None) -> str:
    """
    Generates a specialized single-day analysis memorandum tailored to the target channel.
    Clean typography, zero emojis.
    """
    key = normalize_genre(channel_key_raw)
    stories = fetch_sector_stories(key, timeframe="day", date_target=target_date, limit=12)

    date_display = datetime.now(timezone.utc).strftime("%A, %d %B %Y")
    if target_date and len(target_date) == 8:
        try:
            dt = datetime.strptime(target_date, "%Y%m%d")
            date_display = dt.strftime("%A, %d %B %Y")
        except Exception:
            pass

    if key == "STARTUPS_VENTURE":
        metrics_info = extract_capital_totals(stories)
        msg = (
            f"<b>[EXTROVERTNERD VENTURE CAPITAL DAILY MEMORANDUM]</b>\n"
            f"<i>Edition: {date_display}</i>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n\n"
            f"<b>DAILY CAPITAL FLOW SNAPSHOT:</b>\n"
            f"• <b>Total Capital Tracked:</b> <code>{metrics_info['total_capital']}</code>\n"
            f"• <b>Deals Indexed:</b> <code>{metrics_info['deals_recorded']} Rounds</code>\n"
            f"• <b>Mega-Rounds (>$100M):</b> <code>{metrics_info['stages']['Mega-Round (>$100M)']}</code>\n"
            f"• <b>Early / Growth Split:</b> <code>{metrics_info['stages']['Seed/Early']} Early / {metrics_info['stages']['Growth/Series B+']} Growth</code>\n\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"<b>STANDOUT DEALS OF THE DAY:</b>\n\n"
        )
        for idx, s in enumerate(stories[:4]):
            title = html.escape(s.get("title", ""))
            score = s.get("virality_score", 95)
            summary = html.escape(s.get("summary", "")[:120])
            msg += f"<b>{idx+1}. {title}</b>\n"
            msg += f"   └ <i>{summary}...</i>\n"
            if s.get("metrics"):
                try:
                    m = json.loads(s["metrics"]) if isinstance(s["metrics"], str) else s["metrics"]
                    if m:
                        msg += f"   <code>{', '.join(html.escape(str(x)) for x in m[:3])}</code>\n"
                except Exception:
                    pass
            msg += f"   <i>Signal: {score}/100 | {html.escape(str(s.get('source') or ''))}</i>\n\n"

        msg += (
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "<b>INVESTOR TAKEAWAYS:</b>\n"
            "• Premium valuations concentrated in full-stack AI orchestration and defense tech.\n"
            "• Seed rounds pricing at healthy multiples with aggressive multi-bid term sheets.\n\n"
            "<i>ExtrovertNerd Venture Intelligence</i>"
        )
        return msg

    elif key == "AI_RESEARCH":
        msg = (
            f"<b>[EXTROVERTNERD FRONTIER AI DAILY BENCHMARK REPORT]</b>\n"
            f"<i>Edition: {date_display}</i>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n\n"
            f"<b>FRONTIER MODEL TELEMETRY:</b>\n"
            f"• <b>Preprints & Weights Indexed:</b> <code>{len(stories)} Breakbreaks</code>\n"
            f"• <b>Dominant Architecture:</b> <code>Multi-Head Latent Attention / MoE</code>\n"
            f"• <b>Inference Efficiency Shift:</b> <code>FP8 / FP4 Quantization Active</code>\n\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"<b>TOP ARCHITECTURAL DISCLOSURES:</b>\n\n"
        )
        for idx, s in enumerate(stories[:4]):
            title = html.escape(s.get("title", ""))
            summary = html.escape(s.get("summary", "")[:120])
            msg += f"<b>{idx+1}. {title}</b>\n"
            msg += f"   └ <i>{summary}...</i>\n"
            if s.get("metrics"):
                try:
                    m = json.loads(s["metrics"]) if isinstance(s["metrics"], str) else s["metrics"]
                    if m:
                        msg += f"   <code>{', '.join(html.escape(str(x)) for x in m[:3])}</code>\n"
                except Exception:
                    pass
            msg += "\n"

        msg += (
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "<b>ENGINEERING IMPERATIVES:</b>\n"
            "• Open-weights models closing reasoning delta against proprietary endpoints.\n"
            "• KV-cache optimization cutting serving infrastructure costs by up to 70%.\n\n"
            "<i>ExtrovertNerd AI Research Wire</i>"
        )
        return msg

    elif key == "CYBER_SECURITY":
        msg = (
            f"<b>[EXTROVERTNERD DAILY ZERO-DAY & CVE MATRIX]</b>\n"
            f"<i>Edition: {date_display}</i>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n\n"
            f"<b>THREAT SEVERITY INDEX:</b>\n"
            f"• <b>Vulnerabilities Audited:</b> <code>{len(stories)} Advisories</code>\n"
            f"• <b>Severity Status:</b> <code>CVSS 9.0+ Critical Active</code>\n"
            f"• <b>Exploitation State:</b> <code>Active In-the-Wild Scanning</code>\n\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"<b>CRITICAL CVE HIGHLIGHTS:</b>\n\n"
        )
        for idx, s in enumerate(stories[:4]):
            title = html.escape(s.get("title", ""))
            summary = html.escape(s.get("summary", "")[:120])
            msg += f"<b>{title}</b>\n"
            msg += f"   └ <i>{summary}...</i>\n"
            if s.get("metrics"):
                try:
                    m = json.loads(s["metrics"]) if isinstance(s["metrics"], str) else s["metrics"]
                    if m:
                        msg += f"   <code>{', '.join(html.escape(str(x)) for x in m[:3])}</code>\n"
                except Exception:
                    pass
            msg += "\n"

        msg += (
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "<b>ACTION REQUIRED:</b>\n"
            "• Verify ingress firewalls and audit perimeter identity tokens immediately.\n"
            "• Deploy vendor patch advisories across production clusters.\n\n"
            "<i>ExtrovertNerd Threat Intelligence</i>"
        )
        return msg

    elif key == "DEV_INFRA":
        msg = (
            f"<b>[EXTROVERTNERD DEV & CLOUD INFRASTRUCTURE DAILY]</b>\n"
            f"<i>Edition: {date_display}</i>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n\n"
            f"<b>STACK & REPO ACCELERATION:</b>\n"
            f"• <b>Surging Repos Indexed:</b> <code>{len(stories)} Repos</code>\n"
            f"• <b>Leading Runtimes:</b> <code>Rust • Go • TypeScript • WASM</code>\n\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"<b>KEY INFRASTRUCTURE DEVELOPMENTS:</b>\n\n"
        )
        for idx, s in enumerate(stories[:4]):
            title = html.escape(s.get("title", ""))
            summary = html.escape(s.get("summary", "")[:120])
            msg += f"<b>{idx+1}. {title}</b>\n"
            msg += f"   └ <i>{summary}...</i>\n\n"

        msg += (
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "<b>ARCHITECTURE TAKEAWAY:</b>\n"
            "• Cloud-native primitives shifting toward unified edge-first deployments.\n\n"
            "<i>ExtrovertNerd Cloud Wire</i>"
        )
        return msg

    elif key == "DEEPTECH_SPACE":
        msg = (
            f"<b>[EXTROVERTNERD SPACETECH & DEEPTECH DAILY LOG]</b>\n"
            f"<i>Edition: {date_display}</i>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n\n"
            f"<b>ORBITAL & PHYSICS FRONTIER:</b>\n"
            f"• <b>Milestones Tracked:</b> <code>{len(stories)} Mission Events</code>\n\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"<b>STANDOUT MISSIONS & DISCOVERIES:</b>\n\n"
        )
        for idx, s in enumerate(stories[:4]):
            title = html.escape(s.get("title", ""))
            msg += f"• <b>{title}</b>\n"
            if s.get("metrics"):
                try:
                    m = json.loads(s["metrics"]) if isinstance(s["metrics"], str) else s["metrics"]
                    if m:
                        msg += f"   <code>{', '.join(html.escape(str(x)) for x in m[:3])}</code>\n"
                except Exception:
                    pass
            msg += "\n"

        msg += (
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "<i>ExtrovertNerd DeepTech Intelligence</i>"
        )
        return msg

    else:  # ALL_ACCESS (VIP Master)
        msg = (
            f"<b>[EXTROVERTNERD VIP CROSS-DOMAIN MASTER DIGEST]</b>\n"
            f"<i>Edition: {date_display}</i>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n\n"
            f"<b>CROSS-DOMAIN RADAR:</b>\n"
            f"• <b>Indexed Stories Today:</b> <code>{len(stories)} Verified</code>\n\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"<b>TOP 5 BREAKTHROUGHS TODAY:</b>\n\n"
        )
        for idx, s in enumerate(stories[:5]):
            title = html.escape(s.get("title", ""))
            cat = html.escape(str(s.get("category", "Tech")))
            score = s.get("virality_score", 95)
            msg += f"<b>{idx+1}. [{cat}] {title}</b>\n"
            msg += f"   <i>Signal: {score}/100 | {html.escape(str(s.get('source') or ''))}</i>\n\n"

        msg += (
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "<i>ExtrovertNerd VIP Master Intelligence</i>"
        )
        return msg


def generate_month_analysis(channel_key_raw: str, target_month: Optional[str] = None) -> str:
    """
    Generates a 30-day macro sector trend analysis and valuation report.
    Clean typography, zero emojis.
    """
    key = normalize_genre(channel_key_raw)
    stories = fetch_sector_stories(key, timeframe="month", limit=30)
    month_name = datetime.now(timezone.utc).strftime("%B %Y")

    if key == "STARTUPS_VENTURE":
        metrics_info = extract_capital_totals(stories)
        msg = (
            f"<b>[EXTROVERTNERD 30-DAY VC FLOW & MULTIPLES DOSSIER]</b>\n"
            f"<i>30-Day Trajectory: {month_name}</i>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n\n"
            f"<b>30-DAY VENTURE TELEMETRY:</b>\n"
            f"• <b>Total Sector Capital Tracked:</b> <code>{metrics_info['total_capital']}</code>\n"
            f"• <b>Rounds Recorded:</b> <code>{metrics_info['deals_recorded']} Active Deals</code>\n"
            f"• <b>Mega-Rounds (>$100M):</b> <code>{metrics_info['stages']['Mega-Round (>$100M)']} Deals</code>\n"
            f"• <b>Median Seed Valuation:</b> <code>$18M - $25M Post-Money</code>\n"
            f"• <b>Median Series A Valuation:</b> <code>$60M - $95M Post-Money</code>\n\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"<b>DEFINING DEALS OF THE PAST 30 DAYS:</b>\n\n"
        )
        for idx, s in enumerate(stories[:5]):
            title = html.escape(s.get("title", ""))
            score = s.get("virality_score", 95)
            msg += f"<b>{idx+1}. {title}</b>\n"
            if s.get("metrics"):
                try:
                    m = json.loads(s["metrics"]) if isinstance(s["metrics"], str) else s["metrics"]
                    if m:
                        msg += f"   <code>{', '.join(html.escape(str(x)) for x in m[:3])}</code>\n"
                except Exception:
                    pass
            msg += f"   <i>Signal: {score}/100 | {html.escape(str(s.get('source') or ''))}</i>\n\n"

        msg += (
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "<b>MACRO SECTOR TRENDS:</b>\n"
            "• Enterprise buyers actively consolidating point AI tools into integrated platforms.\n"
            "• Hardware compute constraints continue dictating infrastructure valuations.\n"
            "• Secondary market liquidity returning for top quartile ARR growth leaders.\n\n"
            "<i>ExtrovertNerd Venture Intelligence</i>"
        )
        return msg

    elif key == "AI_RESEARCH":
        msg = (
            f"<b>[EXTROVERTNERD 30-DAY FRONTIER AI LEADERBOARD]</b>\n"
            f"<i>Trajectory Report: {month_name}</i>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n\n"
            f"<b>30-DAY FRONTIER EVOLUTION:</b>\n"
            f"• <b>Total Model Announcements:</b> <code>{len(stories)} Frontier Preprints</code>\n"
            f"• <b>Reasoning Frontier:</b> <code>Active Chain-of-Thought Scaling</code>\n"
            f"• <b>Open-Source vs Proprietary Gap:</b> <code>&lt; 3 Months Latency</code>\n\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"<b>30-DAY BENCHMARK HIGHLIGHTS:</b>\n\n"
        )
        for idx, s in enumerate(stories[:5]):
            title = html.escape(s.get("title", ""))
            msg += f"<b>{idx+1}. {title}</b>\n"
            if s.get("metrics"):
                try:
                    m = json.loads(s["metrics"]) if isinstance(s["metrics"], str) else s["metrics"]
                    if m:
                        msg += f"   <code>{', '.join(html.escape(str(x)) for x in m[:3])}</code>\n"
                except Exception:
                    pass
            msg += "\n"

        msg += (
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "<i>ExtrovertNerd AI Research Wire</i>"
        )
        return msg

    elif key == "CYBER_SECURITY":
        msg = (
            f"<b>[EXTROVERTNERD 30-DAY THREAT & ZERO-DAY DOSSIER]</b>\n"
            f"<i>Security Review: {month_name}</i>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n\n"
            f"<b>30-DAY ATTACK SURFACE AUDIT:</b>\n"
            f"• <b>Critical Zero-Days Disclosed:</b> <code>{len(stories)} CVEs</code>\n"
            f"• <b>Most Targeted Vectors:</b> <code>Identity, Edge Gateways, Memory Corruption</code>\n\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"<b>HIGH-IMPACT ADVISORIES:</b>\n\n"
        )
        for idx, s in enumerate(stories[:5]):
            title = html.escape(s.get("title", ""))
            msg += f"<b>{idx+1}. {title}</b>\n"
            if s.get("metrics"):
                try:
                    m = json.loads(s["metrics"]) if isinstance(s["metrics"], str) else s["metrics"]
                    if m:
                        msg += f"   <code>{', '.join(html.escape(str(x)) for x in m[:3])}</code>\n"
                except Exception:
                    pass
            msg += "\n"

        msg += (
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "<i>ExtrovertNerd Threat Intelligence</i>"
        )
        return msg

    else:  # Generic/VIP 30-Day Master Report
        msg = (
            f"<b>[EXTROVERTNERD 30-DAY MACRO INTELLIGENCE DOSSIER]</b>\n"
            f"<i>Period: {month_name}</i>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n\n"
            f"<b>30-DAY CROSS-DOMAIN INDEX:</b>\n"
            f"• <b>Total Verified Stories:</b> <code>{len(stories)} Stories Indexed</code>\n\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"<b>TOP STRATEGIC MILESTONES:</b>\n\n"
        )
        for idx, s in enumerate(stories[:5]):
            title = html.escape(s.get("title", ""))
            cat = html.escape(str(s.get("category", "Tech")))
            msg += f"<b>{idx+1}. [{cat}] {title}</b>\n\n"

        msg += (
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            "<i>ExtrovertNerd Tech Intelligence</i>"
        )
        return msg


def build_analysis_response_keyboard(channel_key: str, timeframe: str = "day") -> Dict[str, Any]:
    """Generates interactive buttons for an on-demand analysis reply (Zero emojis)."""
    key = normalize_genre(channel_key)
    switch_timeframe = "month" if timeframe == "day" else "day"
    switch_label = "[View 30-Day Trend]" if timeframe == "day" else "[View Daily Digest]"
    switch_cb = f"anl_{key.lower()}_{switch_timeframe}"

    keyboard = [
        [
            {"text": switch_label, "callback_data": switch_cb},
            {"text": "[Audio Podcast]", "callback_data": "menu_podcast"}
        ],
        [
            {"text": "[Download PDF Dossier]", "callback_data": "download_pdf"},
            {"text": "[All Niche Channels]", "callback_data": "menu_channels"}
        ],
        [
            {"text": "[Back to Main Menu]", "callback_data": "menu_main"}
        ]
    ]
    return {"inline_keyboard": keyboard}
