"""
ExtrovertNerd Monospace ASCII Technical Architecture Engine
Renders high-contrast, terminal-grade ASCII architecture, attack vector, and capital flow
diagrams optimized for monospace <pre><code> blocks in Telegram mobile and desktop clients.
STRICT DESIGN: Zero emojis, clean institutional ASCII line-art.
"""

import re
from typing import Dict, Any, Optional


def render_ai_pipeline_ascii(story: Dict[str, Any]) -> str:
    """Renders frontier AI reasoning & inference architecture diagram."""
    scale = "Frontier"
    metrics = story.get("metrics") or []
    for m in (metrics if isinstance(metrics, list) else []):
        m_str = str(m)
        if "B" in m_str or "M" in m_str:
            scale = m_str
            break

    import html as html_lib
    safe_scale = html_lib.escape(str(scale or "")[:10])
    return (
        "<pre><code>"
        "+-----------------------------------------------+\n"
        "|       FRONTIER INFERENCE ARCHITECTURE         |\n"
        "+-----------------------------------------------+\n"
        "  User Prompt\n"
        "       |\n"
        "       v\n"
        "  [Tokenizer &amp; FP8 KV-Cache] ---&gt; Latency: sub-25ms\n"
        "       |\n"
        "       +-----------------------+\n"
        "       |                       |\n"
        "       v                       v\n"
        "  [MoE Route A]          [MoE Route B]\n"
        "  (Reasoning Core)       (Code / Synthesis)\n"
        "       |                       |\n"
        "       +-----------+-----------+\n"
        "                   |\n"
        "                   v\n"
        "        [Speculative Decoding]\n"
        "                   |\n"
        f"                   v [Scale: {safe_scale}]\n"
        "        Verified Output Stream\n"
        "+-----------------------------------------------+"
        "</code></pre>"
    )


def render_security_killchain_ascii(story: Dict[str, Any]) -> str:
    """Renders CVE / Zero-Day attack surface and mitigation pipeline."""
    cve_id = "CVE-ALERT"
    text = f"{story.get('title', '')} {story.get('summary', '')}"
    cve_match = re.search(r"CVE-\d{4}-\d+", text, re.I)
    if cve_match:
        cve_id = cve_match.group(0).upper()

    return (
        "<pre><code>"
        "+-----------------------------------------------+\n"
        f"|  THREAT KILL-CHAIN: {cve_id.ljust(26)}|\n"
        "+-----------------------------------------------+\n"
        "  Threat Actor Ingress (External WAN)\n"
        "       |\n"
        "       v [Unauthenticated Packet Injection]\n"
        "  [Perimeter Edge Gateway]\n"
        "       |\n"
        "       +---> [Vulnerability: Memory Corruption]\n"
        "       |     CVSS Severity: Critical\n"
        "       v\n"
        "  [Remote Code Execution (RCE)]\n"
        "       |\n"
        "  [+] Immediate Defense Line:\n"
        "      - Restrict Port Ingress to Trusted CIDRs\n"
        "      - Deploy Hotfix Patch Binary\n"
        "+-----------------------------------------------+"
        "</code></pre>"
    )


def render_dev_infra_ascii(story: Dict[str, Any]) -> str:
    """Renders cloud infrastructure, proxy, and distributed systems topology."""
    return (
        "<pre><code>"
        "+-----------------------------------------------+\n"
        "|       CLOUD INFRASTRUCTURE TOPOLOGY           |\n"
        "+-----------------------------------------------+\n"
        "  Client Requests (HTTP/3 / gRPC)\n"
        "       |\n"
        "       v\n"
        "  [L4 / L7 Ingress Gateway]\n"
        "       |\n"
        "       +---> [eBPF Network Filter (Kernel Space)]\n"
        "       |     p99 Latency: Sub-Millisecond\n"
        "       v\n"
        "  [Zero-Copy IPC Ring Buffer]\n"
        "       |\n"
        "       +-----------------------+\n"
        "       |                       |\n"
        "       v                       v\n"
        "  [Worker Cluster A]     [Worker Cluster B]\n"
        "  (Stateful Services)    (Stateless Scale)\n"
        "+-----------------------------------------------+"
        "</code></pre>"
    )


def render_venture_flow_ascii(story: Dict[str, Any]) -> str:
    """Renders capital syndication, valuation, and market capitalization waterfall."""
    deal_amt = "$20M+"
    text = f"{story.get('title', '')} {story.get('summary', '')}"
    amt_match = re.search(r"\$(\d+(?:\.\d+)?)\s*([BMKbmk])\b", text)
    if amt_match:
        deal_amt = f"${amt_match.group(1)}{amt_match.group(2).upper()}"

    return (
        "<pre><code>"
        "+-----------------------------------------------+\n"
        f"|  CAPITAL STRUCTURE & SYNDICATE: {deal_amt.ljust(14)}|\n"
        "+-----------------------------------------------+\n"
        "  Lead Institutional Syndicate\n"
        "       |\n"
        "       +---> [Primary Capital Injection]\n"
        "       |     Deal Size: " + deal_amt + "\n"
        "       v\n"
        "  [The Enterprise Core]\n"
        "       |\n"
        "       +-----------------------+\n"
        "       |                       |\n"
        "       v                       v\n"
        "  [R&D / Compute]        [GTM / Enterprise ARR]\n"
        "       |\n"
        "       v\n"
        "  [Market Defense Moat Established]\n"
        "+-----------------------------------------------+"
        "</code></pre>"
    )


def render_space_deeptech_ascii(story: Dict[str, Any]) -> str:
    """Renders orbital mechanics, trial mission, and payload telemetry."""
    return (
        "<pre><code>"
        "+-----------------------------------------------+\n"
        "|         MISSION PROFILE & TELEMETRY           |\n"
        "+-----------------------------------------------+\n"
        "  Ground Stage Ignition\n"
        "       |\n"
        "       v\n"
        "  [Max-Q Dynamic Pressure: Nominal]\n"
        "       |\n"
        "       +---> [Stage Separation (Hot-Staging)]\n"
        "       v\n"
        "  [Orbital Insertion Burn]\n"
        "       |\n"
        "       v\n"
        "  [Target Deployment: LEO / Sun-Sync Orbit]\n"
        "       |\n"
        "       v\n"
        "  Solar Array Deployment & Telemetry Lock\n"
        "+-----------------------------------------------+"
        "</code></pre>"
    )


def get_ascii_diagram_for_channel(channel_key: str, story: Dict[str, Any]) -> str:
    """Retrieves domain-customized ASCII diagram block."""
    key = channel_key.upper()
    if key == "AI_RESEARCH":
        return render_ai_pipeline_ascii(story)
    elif key == "CYBER_SECURITY":
        return render_security_killchain_ascii(story)
    elif key == "DEV_INFRA":
        return render_dev_infra_ascii(story)
    elif key == "STARTUPS_VENTURE":
        return render_venture_flow_ascii(story)
    elif key == "DEEPTECH_SPACE":
        return render_space_deeptech_ascii(story)
    else:  # ALL_ACCESS / General
        cat = (story.get("category") or "").lower()
        if "ai" in cat:
            return render_ai_pipeline_ascii(story)
        elif "security" in cat or "cve" in cat:
            return render_security_killchain_ascii(story)
        elif "space" in cat:
            return render_space_deeptech_ascii(story)
        elif "dev" in cat or "cloud" in cat:
            return render_dev_infra_ascii(story)
        else:
            return render_venture_flow_ascii(story)


# Alias
get_diagram_for_category = get_ascii_diagram_for_channel
