"""
ExtrovertNerd Tailored Channel Formatting & Interactive Action Engine
Specializes visual layout, extracted metrics, and on-demand analysis triggers
for each of the 6 specialized Telegram intelligence channels.
"""

import os
import html
import json
import time
import urllib.parse
from typing import Dict, Any, List, Optional
from platforms.telegram_pro.share_sheet import build_share_payloads

CHANNEL_PROFILES: Dict[str, Dict[str, Any]] = {
    "STARTUPS_VENTURE": {
        "header_tag": "💰 <b>STARTUPS & VENTURE WIRE</b>",
        "day_button": "📊 Day Deal Digest",
        "month_button": "📈 30-Day VC Flow & Multiples",
        "metric_icon": "💰",
        "metric_title": "DEAL & VALUATION METRICS",
        "impact_title": "MARKET DISRUPTION & COMPETITIVE SHIFT",
        "key_focus": "funding"
    },
    "AI_RESEARCH": {
        "header_tag": "🤖 <b>FRONTIER AI & MODEL DISPATCH</b>",
        "day_button": "🔬 Day Model Roundup",
        "month_button": "📊 30-Day Frontier Leaderboard",
        "metric_icon": "🧠",
        "metric_title": "COMPUTE & BENCHMARK SPECS",
        "impact_title": "ENGINEERING & INFERENCE TAKEAWAY",
        "key_focus": "ai"
    },
    "CYBER_SECURITY": {
        "header_tag": "🛡️ <b>CRITICAL CVE & ZERO-DAY RADAR</b>",
        "day_button": "🚨 Day Threat Matrix",
        "month_button": "📈 30-Day Vulnerability Report",
        "metric_icon": "⚠️",
        "metric_title": "CVSS & VULNERABILITY METRICS",
        "impact_title": "DEFENSE & MITIGATION ACTION",
        "key_focus": "security"
    },
    "DEV_INFRA": {
        "header_tag": "💻 <b>CLOUD & DEV INFRASTRUCTURE</b>",
        "day_button": "💻 Day Dev & OSS Radar",
        "month_button": "📊 30-Day Stack & Cloud Shift",
        "metric_icon": "⚡",
        "metric_title": "STACK & BENCHMARK METRICS",
        "impact_title": "DEVELOPER ADOPTION TAKEAWAY",
        "key_focus": "dev"
    },
    "DEEPTECH_SPACE": {
        "header_tag": "🚀 <b>SPACETECH & QUANTUM FRONTIER</b>",
        "day_button": "🚀 Day Mission Log",
        "month_button": "🌌 30-Day DeepTech Dossier",
        "metric_icon": "🔭",
        "metric_title": "MISSION & PHYSICS METRICS",
        "impact_title": "STRATEGIC AEROSPACE IMPACT",
        "key_focus": "space"
    },
    "ALL_ACCESS": {
        "header_tag": "👑 <b>VIP MASTER RADAR</b>",
        "day_button": "🌅 Day Master Digest",
        "month_button": "📑 30-Day Macro Tech Report",
        "metric_icon": "📊",
        "metric_title": "CROSS-DOMAIN METRICS",
        "impact_title": "MACRO STRATEGIC IMPACT",
        "key_focus": "all"
    }
}


def get_profile(channel_key: str) -> Dict[str, Any]:
    """Retrieves profile configuration with fallback."""
    return CHANNEL_PROFILES.get(channel_key.upper(), CHANNEL_PROFILES["ALL_ACCESS"])


def format_tailored_alert(story: Dict[str, Any], channel_key: str = "ALL_ACCESS") -> str:
    """
    Renders an audience-tailored executive alert optimized for the specific channel.
    E.g. Startups & VC highlights valuation, investors & multiples; Security highlights CVSS & exploit state.
    """
    profile = get_profile(channel_key)
    title = story.get("title", "")
    summary = story.get("summary", "")
    covered_by = story.get("covered_by", story.get("source", "Verified Wire"))
    score = story.get("virality_score", 95)
    why = story.get("why_it_matters", "")
    link = story.get("link", "")
    event_type = story.get("event_type", "MILESTONE")
    key_devs = story.get("key_developments", [])
    exec_impact = story.get("executive_impact", {})

    header = f"{profile['header_tag']} &nbsp;|&nbsp; <code>Signal {score}/100</code> &nbsp;|&nbsp; <i>{event_type}</i>\n"
    header += "━━━━━━━━━━━━━━━━━━━━━━\n"
    header += f"<b>{html.escape(title)}</b>\n\n"

    # Briefing Section
    briefing_text = ""
    if key_devs and isinstance(key_devs, list):
        briefing_text = "\n".join([f"• {html.escape(str(d))}" for d in key_devs[:3]])
    elif summary:
        briefing_text = html.escape(summary)

    msg = header
    if briefing_text:
        msg += f"⏱️ <b>30-SEC BRIEFING:</b>\n{briefing_text}\n\n"

    # Tailored Metrics Section
    metrics = story.get("metrics")
    if isinstance(metrics, str):
        try:
            metrics = json.loads(metrics)
        except Exception:
            metrics = [metrics]
    if metrics:
        clean_m = [f"<code>{html.escape(str(m))}</code>" for m in metrics[:4]]
        msg += f"{profile['metric_icon']} <b>{profile['metric_title']}:</b>\n{' &nbsp;•&nbsp; '.join(clean_m)}\n\n"

    # Direct Quote
    quotes = story.get("key_quotes")
    if isinstance(quotes, str):
        try:
            quotes = json.loads(quotes)
        except Exception:
            quotes = [quotes]
    if quotes and len(quotes) > 0:
        msg += f"💬 <b>EXECUTIVE VOICE:</b>\n<i>\"{html.escape(str(quotes[0]))}\"</i>\n\n"

    # Tailored Impact Takeaway
    if isinstance(exec_impact, str):
        try:
            exec_impact = json.loads(exec_impact)
        except Exception:
            exec_impact = None

    if profile["key_focus"] == "funding" and isinstance(exec_impact, dict) and exec_impact.get("business_investor"):
        msg += f"💼 <b>{profile['impact_title']}:</b>\n{html.escape(str(exec_impact['business_investor']))}\n\n"
    elif profile["key_focus"] == "dev" and isinstance(exec_impact, dict) and exec_impact.get("developer_engineer"):
        msg += f"🛠️ <b>{profile['impact_title']}:</b>\n{html.escape(str(exec_impact['developer_engineer']))}\n\n"
    elif why:
        msg += f"💡 <b>{profile['impact_title']}:</b>\n{html.escape(why)}\n\n"

    # Source & Footer
    msg += "━━━━━━━━━━━━━━━━━━━━━━\n"
    msg += f"📢 <b>Source:</b> {html.escape(covered_by)}"
    if link:
        msg += f" &nbsp;|&nbsp; 🔗 <a href='{link}'>Direct Wire Link</a>"
    msg += "\n🔒 <i>ExtrovertNerd Tech Intelligence</i>"
    return msg


def build_tailored_keyboard(story: Dict[str, Any], channel_key: str = "ALL_ACCESS") -> Dict[str, Any]:
    """
    Builds customized inline keyboard for the channel, including:
    - 1-Tap button to request entire Day Deal / Threat / Benchmark digest
    - 1-Tap button to request 30-Day Historical Sector Analysis
    - Live community reactions
    - Audio narration & share sheet
    """
    profile = get_profile(channel_key)
    sid = str(story.get("id") or str(abs(hash(story.get("title", "")))))[:12]
    link = story.get("link") or story.get("primary_url") or "https://t.me/extrovertNerd_news_bot"
    date_code = time.strftime("%Y%m%d")

    # Deep links into the bot to trigger instant on-demand analysis
    bot_base = "https://t.me/extrovertNerd_news_bot"
    day_deep_link = f"{bot_base}?start=req_day_{channel_key.lower()}_{date_code}"
    month_deep_link = f"{bot_base}?start=req_month_{channel_key.lower()}_{date_code}"
    audio_deep_link = f"{bot_base}?start=audio_{sid}"
    story_deep_link = f"{bot_base}?start=story_{sid}"

    share_payloads = build_share_payloads(story)

    buttons = [
        # Row 1: Tailored On-Demand Analysis Triggers
        [
            {"text": profile["day_button"], "url": day_deep_link},
            {"text": profile["month_button"], "url": month_deep_link}
        ],
        # Row 2: Live Community Consensus Reactions
        [
            {"text": "🔥 High Signal", "callback_data": f"rx_fire_{sid}"},
            {"text": "💡 Innovation", "callback_data": f"rx_bulb_{sid}"},
            {"text": "⚠️ Overhyped", "callback_data": f"rx_hype_{sid}"}
        ],
        # Row 3: Audio & Instant Multimedia Access
        [
            {"text": "🎙️ Audio (45s)", "url": audio_deep_link},
            {"text": "🔬 Deep Dive", "url": story_deep_link},
            {"text": "🔖 Bookmark", "callback_data": f"bmk_{sid}"}
        ],
        # Row 4: Omni-Platform Sharing & Direct Source
        [
            {"text": "🚀 1-Tap Share", "url": share_payloads["telegram_url"]},
            {"text": "🔗 Source Wire", "url": link}
        ]
    ]

    return {"inline_keyboard": buttons}
