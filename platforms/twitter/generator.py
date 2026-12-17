"""
ExtrovertNerd Institutional Twitter / X Thread Generator Engine
Produces high-retention technical breakdown threads:
1. Technical Teardowns (5 Tweets with embedded Monospace ASCII Blueprints).
2. Daily Macro Intelligence Digest (7 Tweets covering the 5 strategic shifts).
STRICT DESIGN: Zero emojis, institutional typography, 100% ExtrovertNerd branded.
"""

import os
import re
from typing import List, Dict, Any, Optional


def get_compact_ascii_for_twitter(cat: str) -> str:
    """Returns a high-retention monospace ASCII diagram calibrated under 230 characters."""
    cat_lower = (cat or "").lower()
    if "ai" in cat_lower or "model" in cat_lower:
        return (
            "+-----------------------------+\n"
            "|   AI INFERENCE PIPELINE     |\n"
            "+-----------------------------+\n"
            "  [Prompt] -> [KV Cache (FP8)]\n"
            "       |\n"
            "       v (sub-25ms)\n"
            "  [MoE Cluster: 1.8TB/s NVLink]\n"
            "       v\n"
            "  [Synthesized Reasoning Token]"
        )
    elif "security" in cat_lower or "cve" in cat_lower:
        return (
            "+-----------------------------+\n"
            "|      CVE THREAT MATRIX      |\n"
            "+-----------------------------+\n"
            "  [Unauth Payload: Port 22]\n"
            "       |\n"
            "       v (Bypass PAM)\n"
            "  [Memory Heap Spray -> RCE]\n"
            "       v\n"
            "  [Root Privilege Compromise]"
        )
    elif "space" in cat_lower:
        return (
            "+-----------------------------+\n"
            "|       MISSION PROFILE       |\n"
            "+-----------------------------+\n"
            "  [Ground Stage: Max-Q]\n"
            "       |\n"
            "       v (Hot-Staging)\n"
            "  [Cryogenic Transfer in LEO]\n"
            "       v\n"
            "  [Target Deployment / Nominal]"
        )
    elif "dev" in cat_lower or "infra" in cat_lower:
        return (
            "+-----------------------------+\n"
            "|     EDGE TOPOLOGY ARCH      |\n"
            "+-----------------------------+\n"
            "  [Client Traffic] -> [Anycast]\n"
            "       |\n"
            "       v (-42% Power Draw)\n"
            "  [Custom ARM Neoverse Cores]\n"
            "       v\n"
            "  [Sub-10ms Global Response]"
        )
    else:  # Venture
        return (
            "+-----------------------------+\n"
            "|     CAPITAL WATERFALL       |\n"
            "+-----------------------------+\n"
            "  [Tier-1 Syndicate: Series]\n"
            "       |\n"
            "       v (Compute Expansion)\n"
            "  [R&D Moat -> Enterprise GTM]\n"
            "       v\n"
            "  [ARR Scale & Multiples]"
        )


def clean_text_for_tweet(text: str, max_len: int = 270) -> str:
    """Safely cleans and truncates text to fit comfortably within Twitter character limits."""
    clean = " ".join((text or "").split()).strip()
    if len(clean) > max_len:
        return clean[:max_len - 3] + "..."
    return clean


def build_twitter_story_teardown(
    story: Dict[str, Any],
    output_folder: Optional[str] = None
) -> List[str]:
    """
    Renders an in-depth 5-part technical architecture teardown thread for X/Twitter.
    Features:
    - Tweet 1: Hook, hard metrics, and verified source wire.
    - Tweet 2: Monospace ASCII Architecture Blueprint.
    - Tweet 3: Technical & Engineering Takeaway (latency, blast radius, compute scale).
    - Tweet 4: Market Dynamics, Valuations & Competitor Disruption.
    - Tweet 5: Verifiable Wire Link & ExtrovertNerd Research Wire CTA.
    """
    title = story.get("title", "High-Signal Breakthrough")
    cat = (story.get("category") or "Tech Intelligence").upper()
    source = story.get("source") or "Verified Wire"
    raw_link = str(story.get("link") or story.get("primary_url") or "").strip()
    link = raw_link if raw_link.lower().startswith(("http://", "https://")) else ""
    summary = story.get("summary", "")
    why = story.get("why_it_matters", "")
    metrics = story.get("metrics") or []
    if isinstance(metrics, str):
        metrics = [metrics]

    clean_metrics = " • ".join([str(m) for m in metrics[:3]]) if metrics else "Verified Milestone"

    tweets = []

    # Tweet 1: Executive Hook
    t1 = (
        f"[TECHNICAL TEARDOWN: {clean_text_for_tweet(title, 140)}]\n\n"
        f"Domain: {cat}\n"
        f"Key Metrics: {clean_metrics}\n"
        f"Source: {source}\n\n"
        f"A 2-minute architectural teardown. [Thread: 1/5]"
    )
    tweets.append(t1.strip())

    # Tweet 2: Monospace ASCII Architecture Blueprint
    clean_diagram = get_compact_ascii_for_twitter(cat).strip()
    t2 = (
        f"[SYSTEM BLUEPRINT]\n"
        f"{clean_diagram}\n\n"
        f"[Thread: 2/5]"
    )
    tweets.append(t2.strip())

    # Tweet 3: Technical & Engineering Impact
    exec_impact = story.get("executive_impact") or {}
    eng_takeaway = ""
    if isinstance(exec_impact, dict) and exec_impact.get("developer_engineer"):
        eng_takeaway = str(exec_impact["developer_engineer"])
    elif why:
        eng_takeaway = why

    eng_text = clean_text_for_tweet(eng_takeaway or summary, 200)
    t3 = (
        f"[ENGINEERING IMPACT]\n\n"
        f"{eng_text}\n\n"
        f"[Thread: 3/5]"
    )
    tweets.append(t3.strip())

    # Tweet 4: Market Dynamics & Valuation Comps
    mkt_takeaway = ""
    if isinstance(exec_impact, dict) and exec_impact.get("investor_market"):
        mkt_takeaway = str(exec_impact["investor_market"])
    elif summary and summary != eng_text:
        mkt_takeaway = summary
    else:
        mkt_takeaway = f"Shifts the competitive landscape across {cat} enterprise adoption."

    mkt_text = clean_text_for_tweet(mkt_takeaway, 200)
    t4 = (
        f"[MARKET & COMPETITIVE DYNAMICS]\n\n"
        f"{mkt_text}\n\n"
        f"[Thread: 4/5]"
    )
    tweets.append(t4.strip())

    # Tweet 5: Summary & ExtrovertNerd Research Wire CTA
    wire_block = f"Direct Source Wire:\n{link}\n\n" if link else ""
    t5 = (
        f"[RESEARCH WIRE & FULL DOSSIER]\n\n"
        f"{wire_block}"
        f"For real-time institutional dossiers and context interrogation:\n"
        f"https://t.me/extrovertNerd_news_bot\n\n"
        f"[Thread: 5/5 | ExtrovertNerd Tech Intelligence]"
    )
    tweets.append(t5.strip())

    if output_folder:
        os.makedirs(output_folder, exist_ok=True)
        sid = str(story.get("id") or str(abs(hash(title))))[:12]
        teardown_file = os.path.join(output_folder, f"twitter_teardown_{sid}.txt")
        with open(teardown_file, "w", encoding="utf-8") as f:
            f.write(("\n\n" + "─" * 40 + "\n\n").join(tweets) + "\n")

    return tweets


def build_twitter_macro_digest(
    top_stories: List[Dict[str, Any]],
    date_str: str,
    output_folder: str
) -> str:
    """
    Renders an authoritative 7-part daily macro briefing thread for X/Twitter.
    - Tweet 1: Executive Macro Hook.
    - Tweets 2-6: Top 5 Strategic Shifts (one per sector).
    - Tweet 7: Conclusion & ExtrovertNerd Research Wire CTA.
    """
    os.makedirs(output_folder, exist_ok=True)
    tweets = []

    # Tweet 1: Hook
    tweets.append(
        f"[EXECUTIVE TECH BRIEFING: 5 KEY SHIFTS — {date_str.upper()}]\n\n"
        f"Structural technological shifts reshaping AI, zero-day defense, infrastructure, and venture capital today.\n\n"
        f"A 2-minute synthesis. [Thread: 1/7]"
    )

    # Tweets 2-6: The 5 Shifts
    selected = top_stories[:5]
    for idx, story in enumerate(selected, start=1):
        title = story.get("title", "")
        summary = story.get("summary", "")
        why = story.get("why_it_matters", "")
        cat = (story.get("category") or "TECH").upper()
        metrics = story.get("metrics") or []
        if isinstance(metrics, str):
            metrics = [metrics]

        metric_str = f"Metrics: {' • '.join(metrics[:2])}\n" if metrics else ""

        body_text = clean_text_for_tweet(why or summary, 150)
        tweet = (
            f"[{idx}/5 | {cat}]\n"
            f"{clean_text_for_tweet(title, 110)}\n\n"
            f"{metric_str}"
            f"Impact: {body_text}\n\n"
            f"[Thread: {idx + 1}/7]"
        )
        tweets.append(tweet.strip())

    # Tweet 7: Wrap & CTA
    tweets.append(
        f"[EXTROVERTNERD TERMINAL ACCESS]\n\n"
        f"Read full board-ready PDF memorandums and query our intelligence vault on Telegram:\n\n"
        f"https://t.me/extrovertNerd_news_bot\n\n"
        f"Follow @extrovertnerd for daily institutional tech radar.\n"
        f"[Thread: 7/7 | ExtrovertNerd Tech Intelligence]"
    )

    thread_file = os.path.join(output_folder, "twitter_thread.txt")
    with open(thread_file, "w", encoding="utf-8") as f:
        f.write(("\n\n" + "─" * 40 + "\n\n").join(tweets) + "\n")

    return thread_file


def build_twitter_thread(
    top_10: List[Dict[str, Any]],
    date_str: str,
    output_folder: str
) -> str:
    """Backward compatible entrypoint for existing pipeline calls."""
    return build_twitter_macro_digest(top_10, date_str, output_folder)
