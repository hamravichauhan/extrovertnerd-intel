"""
ExtrovertNerd Multi-Perspective Intelligence Engine
Allows readers to dynamically mutate a single Telegram post across 4 specialized angles:
1. Executive 30s (Bloomberg C-Suite Briefing)
2. Tech Specs & Benchmarks (Engineering & Monospace ASCII Blueprint)
3. VC & Market Moat (Valuation, Incumbents Disrupted, Capital Flow)
4. Red Team & Security (Attack Surface, CVSS, Exploit Chains, Mitigation)
STRICT DESIGN: Zero emojis, institutional typography, instant in-place mutation.
"""

import html
import json
from typing import Dict, Any, List, Optional
from platforms.telegram_pro.ascii_diagrams import get_ascii_diagram_for_channel


PERSPECTIVE_KEYS = ["executive_30s", "tech_specs", "vc_market", "security_threat"]

PERSPECTIVE_LABELS = {
    "executive_30s": "Executive 30s",
    "tech_specs": "Tech Specs",
    "vc_market": "VC / Moat",
    "security_threat": "Security / Threat"
}


def format_perspective_post(story: Dict[str, Any], perspective: str = "executive_30s", channel_key: str = "ALL_ACCESS") -> str:
    """Formats story into one of the 4 institutional perspectives."""
    title = html.escape(story.get("title", ""))
    summary = html.escape(story.get("summary", ""))
    score = story.get("virality_score", 95)
    source = html.escape(story.get("covered_by", story.get("source", "Verified Wire")))
    link = story.get("link", "")
    metrics = story.get("metrics") or []
    if isinstance(metrics, str):
        try:
            metrics = json.loads(metrics)
        except Exception:
            metrics = [metrics]

    clean_metrics = [f"<code>{html.escape(str(m))}</code>" for m in metrics[:4]] if metrics else ["<code>Verified Wire</code>"]
    exec_impact = story.get("executive_impact") or {}
    if isinstance(exec_impact, str):
        try:
            exec_impact = json.loads(exec_impact)
        except Exception:
            exec_impact = {}

    quotes = story.get("key_quotes") or []
    if isinstance(quotes, str):
        try:
            quotes = json.loads(quotes)
        except Exception:
            quotes = [quotes]

    if perspective == "tech_specs":
        msg = (
            f"<b>[TECH SPECIFICATION & ARCHITECTURE DOSSIER]</b>\n"
            f"Signal: <code>{score}/100</code> | Focus: Engineering Deep-Dive\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"<b>{title}</b>\n\n"
            f"<b>SYSTEM ARCHITECTURE & BENCHMARK SPECS:</b>\n"
            f"{' • '.join(clean_metrics)}\n\n"
            f"<b>CORE IMPLEMENTATION FOOTPRINT:</b>\n"
            f"{summary}\n\n"
        )
        if exec_impact.get("developer_engineer"):
            msg += (
                f"<b>ENGINEERING TAKEAWAY:</b>\n"
                f"{html.escape(str(exec_impact['developer_engineer']))}\n\n"
            )
        # Monospace ASCII Diagram
        msg += (
            f"<b>SYSTEM BLUEPRINT:</b>\n"
            f"{get_ascii_diagram_for_channel(channel_key, story)}\n\n"
        )

    elif perspective == "vc_market":
        msg = (
            f"<b>[VENTURE CAPITAL & MARKET DEFECT DOSSIER]</b>\n"
            f"Signal: <code>{score}/100</code> | Focus: Valuation & Moat Defensibility\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"<b>{title}</b>\n\n"
            f"<b>VALUATION & CAPITAL METRICS:</b>\n"
            f"{' • '.join(clean_metrics)}\n\n"
            f"<b>CORE BUSINESS THESIS:</b>\n"
            f"{summary}\n\n"
        )
        if exec_impact.get("business_investor"):
            msg += (
                f"<b>DISRUPTED INCUMBENTS & COMPETITIVE MOAT:</b>\n"
                f"{html.escape(str(exec_impact['business_investor']))}\n\n"
            )
        why = story.get("why_it_matters")
        if why:
            msg += (
                f"<b>MARKET CATALYST:</b>\n"
                f"{html.escape(why)}\n\n"
            )

    elif perspective == "security_threat":
        msg = (
            f"<b>[THREAT INTELLIGENCE & ZERO-DAY RADAR]</b>\n"
            f"Signal: <code>{score}/100</code> | Focus: Attack Surface & Mitigation\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"<b>{title}</b>\n\n"
            f"<b>ATTACK SURFACE METRICS:</b>\n"
            f"{' • '.join(clean_metrics)}\n\n"
            f"<b>EXPLOIT ROOT CAUSE & VULNERABILITY ANALYSIS:</b>\n"
            f"{summary}\n\n"
            f"<b>IMMEDIATE MITIGATION PROTOCOL:</b>\n"
            f"• Restrict exposed ingress endpoints to trusted IP CIDR blocks.\n"
            f"• Audit authentication session tokens and enforce MFA perimeter validation.\n"
            f"• Apply official vendor patch advisory.\n\n"
        )

    else:  # default: executive_30s
        msg = (
            f"<b>[EXECUTIVE 30-SECOND INTELLIGENCE BRIEFING]</b>\n"
            f"Signal: <code>{score}/100</code> | Edition: High-Density Flash\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"<b>{title}</b>\n\n"
            f"<b>HIGH-SIGNAL METRICS:</b>\n"
            f"{' • '.join(clean_metrics)}\n\n"
            f"<b>EXECUTIVE TAKEAWAYS:</b>\n"
            f"{summary}\n\n"
        )
        if quotes and len(quotes) > 0:
            msg += (
                f"<b>EXECUTIVE VOICE:</b>\n"
                f"<i>\"{html.escape(str(quotes[0]))}\"</i>\n\n"
            )

    from platforms.telegram_pro.config import safe_tg_href
    msg += "━━━━━━━━━━━━━━━━━━━━━━\n"
    msg += f"<b>Source:</b> {source}"
    safe_lnk = safe_tg_href(link)
    if safe_lnk:
        msg += f" | <a href='{safe_lnk}'>Direct Wire Link</a>"
    msg += "\n<i>ExtrovertNerd Tech Intelligence</i>"
    return msg


def build_perspective_keyboard(story: Dict[str, Any], current_perspective: str = "executive_30s", channel_key: str = "ALL_ACCESS") -> Dict[str, Any]:
    """
    Builds keyboard with 4-way in-place perspective mutation buttons,
    conviction voting, interrogation trigger, and direct PDF generation.
    """
    sid = str(story.get("id") or str(abs(hash(story.get("title", "")))))[:12]
    bot_base = "https://t.me/extrovertNerd_news_bot"
    ask_deep_link = f"{bot_base}?start=ask_{sid}"
    pdf_deep_link = f"{bot_base}?start=pdf_{sid}"
    share_deep_link = f"{bot_base}?start=share_{sid}"

    # Row 1 & 2: 4 Perspective Toggle Buttons with Active State Indicator
    p_buttons_row1 = []
    p_buttons_row2 = []

    for k in ["executive_30s", "tech_specs"]:
        label = f"[{PERSPECTIVE_LABELS[k]}]"
        if k == current_perspective:
            label = f"[= {PERSPECTIVE_LABELS[k]} =]"
        p_buttons_row1.append({"text": label, "callback_data": f"persp_{k}_{sid}_{channel_key}"})

    for k in ["vc_market", "security_threat"]:
        label = f"[{PERSPECTIVE_LABELS[k]}]"
        if k == current_perspective:
            label = f"[= {PERSPECTIVE_LABELS[k]} =]"
        p_buttons_row2.append({"text": label, "callback_data": f"persp_{k}_{sid}_{channel_key}"})

    from platforms.telegram_pro.conviction_engine import get_conviction_stats
    from platforms.telegram_pro.config import safe_tg_href
    try:
        conv_stats = get_conviction_stats(str(story.get("id") or sid))
    except Exception:
        conv_stats = {"signal_label": "[Vote Signal (0)]", "overhype_label": "[Vote Overhyped (0)]"}
    safe_source_url = safe_tg_href(story.get("link"))

    buttons = [
        # Perspective Mutation Toggles
        p_buttons_row1,
        p_buttons_row2,
        # Live Institutional Conviction
        [
            {"text": conv_stats["signal_label"], "callback_data": f"conv_sig_{sid}"},
            {"text": conv_stats["overhype_label"], "callback_data": f"conv_hyp_{sid}"}
        ],
        # Context Interrogation & Executive PDF Dossier
        [
            {"text": "[Interrogate Intelligence]", "url": ask_deep_link},
            {"text": "[Download PDF Dossier]", "url": pdf_deep_link}
        ],
        # Direct Share & Source
        [
            {"text": "[1-Tap Share]", "url": share_deep_link},
            *([{"text": "[Source Wire]", "url": safe_source_url}] if safe_source_url else []),
        ],
        [
            {"text": "[Top Stories Deck]", "callback_data": "page_top_0_scan"},
            {"text": "[Main Menu]", "callback_data": "menu_main"}
        ]
    ]

    return {"inline_keyboard": buttons}
