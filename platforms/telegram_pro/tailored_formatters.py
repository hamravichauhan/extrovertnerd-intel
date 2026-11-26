"""
ExtrovertNerd Tailored Channel Formatting & Interactive Action Engine
Specializes visual layout, extracted metrics, ASCII technical blueprints,
and on-demand analysis triggers for each of the 6 specialized Telegram intelligence channels.
STRICT INSTITUTIONAL DESIGN: Zero emojis, executive typography, Bloomberg/Axios-style brackets.
"""

import os
import re
import html
import json
import time
import urllib.parse
from typing import Dict, Any, List, Optional
from platforms.telegram_pro.share_sheet import build_share_payloads
from platforms.telegram_pro.ascii_diagrams import get_ascii_diagram_for_channel
from platforms.telegram_pro.conviction_engine import get_conviction_stats

CHANNEL_PROFILES: Dict[str, Dict[str, Any]] = {
    "STARTUPS_VENTURE": {
        "header_tag": "<b>[STARTUPS & VENTURE WIRE]</b>",
        "day_button": "[Day Deal Digest]",
        "month_button": "[30-Day VC Flow & Multiples]",
        "accent_color": "#10b981",  # Emerald Green
        "metric_icon": "",
        "metric_title": "DEAL & VALUATION METRICS",
        "section_1_title": "THE COMPANY & CORE THESIS",
        "section_2_title": "TRACTION & UNIT ECONOMICS",
        "section_3_title": "DISRUPTED INCUMBENTS & COMPETITIVE MOAT",
        "key_focus": "funding"
    },
    "AI_RESEARCH": {
        "header_tag": "<b>[FRONTIER AI & MODEL DISPATCH]</b>",
        "day_button": "[Day Model Roundup]",
        "month_button": "[30-Day Frontier Leaderboard]",
        "accent_color": "#818cf8",  # Electric Indigo
        "metric_icon": "",
        "metric_title": "COMPUTE & BENCHMARK SPECS",
        "section_1_title": "ARCHITECTURAL INNOVATION",
        "section_2_title": "VERIFIED BENCHMARKS vs BASELINES",
        "section_3_title": "DEVELOPER & SERVING FOOTPRINT",
        "key_focus": "ai"
    },
    "CYBER_SECURITY": {
        "header_tag": "<b>[CRITICAL CVE & ZERO-DAY RADAR]</b>",
        "day_button": "[Day Threat Matrix]",
        "month_button": "[30-Day Vulnerability Report]",
        "accent_color": "#ef4444",  # Threat Crimson
        "metric_icon": "",
        "metric_title": "CVSS & VULNERABILITY METRICS",
        "section_1_title": "EXPLOIT MECHANICS & ROOT CAUSE",
        "section_2_title": "AFFECTED SYSTEMS & VERSIONS",
        "section_3_title": "IMMEDIATE MITIGATION COMMAND",
        "key_focus": "security"
    },
    "DEV_INFRA": {
        "header_tag": "<b>[CLOUD & DEV INFRASTRUCTURE WIRE]</b>",
        "day_button": "[Day Dev & OSS Radar]",
        "month_button": "[30-Day Stack & Cloud Shift]",
        "accent_color": "#a855f7",  # Hyper Violet
        "metric_icon": "",
        "metric_title": "STACK & BENCHMARK METRICS",
        "section_1_title": "ARCHITECTURAL SHIFT",
        "section_2_title": "BENCHMARK COMPARISON",
        "section_3_title": "INTEGRATION FOOTPRINT",
        "key_focus": "dev"
    },
    "DEEPTECH_SPACE": {
        "header_tag": "<b>[SPACETECH & QUANTUM FRONTIER]</b>",
        "day_button": "[Day Mission Log]",
        "month_button": "[30-Day DeepTech Dossier]",
        "accent_color": "#06b6d4",  # Starlight Cyan
        "metric_icon": "",
        "metric_title": "MISSION & PHYSICS METRICS",
        "section_1_title": "MISSION & TRIAL MILESTONE",
        "section_2_title": "HARDWARE & PROPULSION SPECS",
        "section_3_title": "STRATEGIC & CIVILIZATION IMPACT",
        "key_focus": "space"
    },
    "ALL_ACCESS": {
        "header_tag": "<b>[EXTROVERTNERD VIP MASTER RADAR]</b>",
        "day_button": "[Day Master Digest]",
        "month_button": "[30-Day Macro Tech Report]",
        "accent_color": "#f59e0b",  # VIP Gold
        "metric_icon": "",
        "metric_title": "CROSS-DOMAIN METRICS",
        "section_1_title": "MACRO CATALYST",
        "section_2_title": "CROSS-INDUSTRY RIPPLE EFFECTS",
        "section_3_title": "EXECUTIVE DECISION IMPERATIVE",
        "key_focus": "all"
    }
}


def get_profile(channel_key: str) -> Dict[str, Any]:
    """Retrieves profile configuration with guaranteed fallback."""
    return CHANNEL_PROFILES.get(channel_key.upper(), CHANNEL_PROFILES["ALL_ACCESS"])


def extract_domain_metrics(story: Dict[str, Any], channel_key: str) -> List[str]:
    """Extracts or synthesizes audience-specific metric badges (clean text, no emojis)."""
    raw_metrics = story.get("metrics") or []
    if isinstance(raw_metrics, str):
        try:
            raw_metrics = json.loads(raw_metrics)
        except Exception:
            raw_metrics = [raw_metrics]

    text = f"{story.get('title', '')} {story.get('summary', '')} {' '.join([str(m) for m in raw_metrics])}"
    metrics_out = []

    if channel_key == "STARTUPS_VENTURE":
        amt_match = re.search(r"\$(\d+(?:\.\d+)?)\s*([BMKbmk])\b", text)
        if amt_match:
            metrics_out.append(f"Deal: ${amt_match.group(1)}{amt_match.group(2).upper()}")
        val_match = re.search(r"(\$\d+(?:\.\d+)?\s*[BMKbmk])\s+valuation", text, re.I)
        if val_match:
            metrics_out.append(f"Valuation: {val_match.group(1).upper()}")
        stage_match = re.search(r"\b(Seed|Series [A-F]|Pre-IPO|M&A|Growth Round)\b", text, re.I)
        if stage_match:
            metrics_out.append(stage_match.group(1).title())
        if not metrics_out and raw_metrics:
            metrics_out = [str(m) for m in raw_metrics[:3]]
        if not metrics_out:
            metrics_out = ["Venture Backed", "Active Syndicate", "Growth Stage"]

    elif channel_key == "AI_RESEARCH":
        param_match = re.search(r"\b(\d+B|\d+M)\b", text, re.I)
        if param_match:
            metrics_out.append(f"Scale: {param_match.group(1).upper()}")
        if "moe" in text.lower():
            metrics_out.append("Architecture: MoE")
        if any(k in text.lower() for k in ["fp8", "fp4"]):
            metrics_out.append("Precision: FP8 Quant")
        bench_match = re.search(r"\b(MMLU|SWE-bench|HumanEval|MATH)\s*[:=]?\s*(\d+(?:\.\d+)?%?)", text, re.I)
        if bench_match:
            metrics_out.append(f"{bench_match.group(1)}: {bench_match.group(2)}")
        if not metrics_out and raw_metrics:
            metrics_out = [str(m) for m in raw_metrics[:3]]
        if not metrics_out:
            metrics_out = ["Frontier Scale", "FP8 Inference", "Reasoning Model"]

    elif channel_key == "CYBER_SECURITY":
        cve_match = re.search(r"\bCVE-\d{4}-\d+\b", text, re.I)
        if cve_match:
            metrics_out.append(cve_match.group(0).upper())
        cvss_match = re.search(r"\bCVSS\s*[:=]?\s*(\d+(?:\.\d+)?)", text, re.I)
        if cvss_match:
            metrics_out.append(f"CVSS: {cvss_match.group(1)} Critical")
        if any(k in text.lower() for k in ["zero-day", "0-day", "in the wild", "in-the-wild"]):
            metrics_out.append("Status: Active Zero-Day")
        if any(k in text.lower() for k in ["rce", "remote code execution"]):
            metrics_out.append("Impact: Remote Code Exec")
        if not metrics_out and raw_metrics:
            metrics_out = [str(m) for m in raw_metrics[:3]]
        if not metrics_out:
            metrics_out = ["CVSS 9.8 Critical", "Active Exploit", "Patch Required"]

    elif channel_key == "DEV_INFRA":
        lang_match = re.search(r"\b(Rust|Go|Golang|TypeScript|Kubernetes|Docker|WASM|eBPF)\b", text, re.I)
        if lang_match:
            metrics_out.append(f"Stack: {lang_match.group(1)}")
        lat_match = re.search(r"\b(p99|p50|latency)\s*[:=]?\s*(\d+(?:\.\d+)?\s*(?:ms|us|s))", text, re.I)
        if lat_match:
            metrics_out.append(f"{lat_match.group(1)}: {lat_match.group(2)}")
        stars_match = re.search(r"(\d+(?:\.\d+)?k?)\s*(?:stars|github stars)", text, re.I)
        if stars_match:
            metrics_out.append(f"GitHub: {stars_match.group(1)} Stars")
        if not metrics_out and raw_metrics:
            metrics_out = [str(m) for m in raw_metrics[:3]]
        if not metrics_out:
            metrics_out = ["High Throughput", "Low Latency", "OSS Tool"]

    elif channel_key == "DEEPTECH_SPACE":
        orbit_match = re.search(r"\b(LEO|GEO|Lunar|Mars|Orbit|Suborbital)\b", text, re.I)
        if orbit_match:
            metrics_out.append(f"Orbit: {orbit_match.group(1)}")
        pay_match = re.search(r"(\d+(?:\.\d+)?\s*(?:tons|tonnes|kg|lbs))\b", text, re.I)
        if pay_match:
            metrics_out.append(f"Payload: {pay_match.group(1)}")
        veh_match = re.search(r"\b(Starship|Falcon|Electron|New Glenn|Vulcan|SLS)\b", text, re.I)
        if veh_match:
            metrics_out.append(f"Vehicle: {veh_match.group(1)}")
        if not metrics_out and raw_metrics:
            metrics_out = [str(m) for m in raw_metrics[:3]]
        if not metrics_out:
            metrics_out = ["Orbital Insertion", "Flight Proven", "DeepTech Trial"]

    else:  # ALL_ACCESS
        score = story.get("virality_score", 95)
        metrics_out = [f"Signal: {score}/100", story.get("category", "Tech"), "Verified Wire"]

    return metrics_out[:4]


def format_tailored_alert(story: Dict[str, Any], channel_key: str = "ALL_ACCESS") -> str:
    """
    Renders an audience-tailored executive alert optimized for the specific channel.
    Clean typography, zero emojis, Bloomberg/Axios institutional formatting,
    with embedded monospace ASCII architecture blueprint.
    """
    profile = get_profile(channel_key)
    title = story.get("title", "")
    summary = story.get("summary", "")
    covered_by = story.get("covered_by", story.get("source", "Verified Wire"))
    score = story.get("virality_score", 95)
    why = story.get("why_it_matters", "")
    link = story.get("link", "")
    event_type = story.get("event_type") or "MILESTONE"
    key_devs = story.get("key_developments", [])
    exec_impact = story.get("executive_impact", {})

    header = f"{profile['header_tag']} &nbsp;|&nbsp; <code>Signal {score}/100</code> &nbsp;|&nbsp; <i>{event_type}</i>\n"
    header += "━━━━━━━━━━━━━━━━━━━━━━\n"
    header += f"<b>{html.escape(title)}</b>\n\n"

    msg = header

    # Tailored Metrics Section (Formatted as highlighted badge pills)
    domain_metrics = extract_domain_metrics(story, channel_key)
    if domain_metrics:
        clean_m = [f"<code>{html.escape(str(m))}</code>" for m in domain_metrics]
        msg += f"<b>{profile['metric_title']}:</b>\n{' &nbsp;•&nbsp; '.join(clean_m)}\n\n"

    # Section 1: The Core Breakthrough / Thesis
    section_1_body = ""
    if summary:
        section_1_body = html.escape(summary)
    elif key_devs and isinstance(key_devs, list):
        section_1_body = html.escape(str(key_devs[0]))
    if section_1_body:
        msg += f"<b>{profile['section_1_title']}:</b>\n{section_1_body}\n\n"

    # Section 2: Technical Specs / Benchmark / Traction
    section_2_body = ""
    if key_devs and isinstance(key_devs, list) and len(key_devs) > 1:
        section_2_body = "\n".join([f"• {html.escape(str(d))}" for d in key_devs[1:3]])
    elif isinstance(exec_impact, dict) and exec_impact.get("developer_engineer"):
        section_2_body = html.escape(str(exec_impact["developer_engineer"]))
    if section_2_body:
        msg += f"<b>{profile['section_2_title']}:</b>\n{section_2_body}\n\n"

    # Embedded Monospace ASCII Blueprint
    ascii_diagram = get_ascii_diagram_for_channel(channel_key, story)
    msg += f"<b>SYSTEM BLUEPRINT:</b>\n{ascii_diagram}\n\n"

    # Section 3: Strategic Impact / Disrupted Incumbents / Mitigation
    section_3_body = ""
    if isinstance(exec_impact, dict) and exec_impact.get("business_investor"):
        section_3_body = html.escape(str(exec_impact["business_investor"]))
    elif why:
        section_3_body = html.escape(why)
    if section_3_body:
        msg += f"<b>{profile['section_3_title']}:</b>\n{section_3_body}\n\n"

    # Direct Executive Voice
    quotes = story.get("key_quotes")
    if isinstance(quotes, str):
        try:
            quotes = json.loads(quotes)
        except Exception:
            quotes = [quotes]
    if quotes and len(quotes) > 0:
        msg += f"<b>EXECUTIVE VOICE:</b>\n<i>\"{html.escape(str(quotes[0]))}\"</i>\n\n"

    # Source Wire & ExtrovertNerd Footer
    msg += "━━━━━━━━━━━━━━━━━━━━━━\n"
    msg += f"<b>Source:</b> {html.escape(covered_by)}"
    if link:
        msg += f" &nbsp;|&nbsp; <a href='{link}'>Direct Wire Link</a>"
    msg += "\n<i>ExtrovertNerd Tech Intelligence</i>"
    return msg


def build_tailored_keyboard(story: Dict[str, Any], channel_key: str = "ALL_ACCESS") -> Dict[str, Any]:
    """
    Builds customized inline keyboard for the channel (Zero emojis, clean brackets):
    - 1-Tap button to request entire Day Deal / Threat / Benchmark digest
    - 1-Tap button to request 30-Day Historical Sector Analysis
    - Live institutional consensus conviction polling
    - Interrogate intelligence & Executive PDF Dossier triggers
    - Chronological saga stepper & perspective switcher
    """
    profile = get_profile(channel_key)
    sid = str(story.get("id") or str(abs(hash(story.get("title", "")))))[:12]
    link = story.get("link") or story.get("primary_url") or "https://t.me/extrovertNerd_news_bot"
    date_code = time.strftime("%Y%m%d")

    # Deep links into the bot
    bot_base = "https://t.me/extrovertNerd_news_bot"
    day_deep_link = f"{bot_base}?start=req_day_{channel_key.lower()}_{date_code}"
    month_deep_link = f"{bot_base}?start=req_month_{channel_key.lower()}_{date_code}"
    ask_deep_link = f"{bot_base}?start=ask_{sid}"
    pdf_deep_link = f"{bot_base}?start=pdf_{sid}"
    saga_deep_link = f"{bot_base}?start=saga_{sid}"
    persp_deep_link = f"{bot_base}?start=persp_{sid}"

    share_payloads = build_share_payloads(story)
    conv_stats = get_conviction_stats(sid)

    buttons = [
        # Row 1: Tailored On-Demand Analysis Triggers
        [
            {"text": profile["day_button"], "url": day_deep_link},
            {"text": profile["month_button"], "url": month_deep_link}
        ],
        # Row 2: Live Institutional Conviction (Clean percentages)
        [
            {"text": conv_stats["signal_label"], "callback_data": f"conv_sig_{sid}"},
            {"text": conv_stats["overhype_label"], "callback_data": f"conv_hyp_{sid}"}
        ],
        # Row 3: Context Interrogation & Executive PDF Dossier
        [
            {"text": "[Interrogate Intelligence]", "url": ask_deep_link},
            {"text": "[Download PDF Dossier]", "url": pdf_deep_link}
        ],
        # Row 4: Chronological Saga Stepper & Multi-Perspective Switcher
        [
            {"text": "[Story Saga Timeline]", "url": saga_deep_link},
            {"text": "[Perspective Switcher]", "url": persp_deep_link}
        ],
        # Row 5: Omni-Platform Sharing & Direct Source
        [
            {"text": "[1-Tap Share]", "url": share_payloads["telegram_url"]},
            {"text": "[Source Wire]", "url": link}
        ]
    ]

    return {"inline_keyboard": buttons}
