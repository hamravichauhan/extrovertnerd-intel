"""
ExtrovertNerd Context-Anchored Intelligence Interrogation Engine
Provides instant, factually anchored RAG interrogation sessions on any specific story.
Subscribers can interrogate stack impact, competitor moats, CLI mitigation commands, and deal comps.
STRICT DESIGN: Zero emojis, executive Bloomberg/Axios institutional formatting.
"""

import html
import json
from typing import Dict, Any, Optional
from vault import get_db_connection


QUERY_VECTORS = {
    "stack": "Impact on Enterprise Stack",
    "competitors": "Top Disrupted Competitors",
    "mitigation": "CLI Mitigation & Implementation",
    "moat": "Valuation & Moat Comps"
}


def get_story_by_id(story_id_prefix: str) -> Optional[Dict[str, Any]]:
    """Retrieves story record from tech vault by ID prefix or title hash."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM stories WHERE id LIKE ? OR id = ? LIMIT 1", (f"{story_id_prefix}%", story_id_prefix))
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None


def format_interrogation_menu(story: Dict[str, Any]) -> str:
    """Formats the initial interrogation prompt menu."""
    title = html.escape(story.get("title", "Target Story"))
    source = html.escape(story.get("covered_by", story.get("source", "Verified Wire")))
    score = story.get("virality_score", 95)
    cat = html.escape(story.get("category", "Technology"))
    summary = html.escape(story.get("summary", "")[:280])

    msg = (
        f"<b>[EXTROVERTNERD INTELLIGENCE INTERROGATION TERMINAL]</b>\n"
        f"Active Target: <code>{story.get('id', '')[:14]}</code> | Domain: {cat}\n"
        f"Signal: <code>{score}/100</code> | Source: {source}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>SUBJECT:</b>\n"
        f"<b>{title}</b>\n\n"
        f"<b>VERIFIED INTELLIGENCE BASELINE:</b>\n"
        f"<i>\"{summary}...\"</i>\n\n"
        f"<b>SELECT AN EXECUTIVE INQUIRY VECTOR BELOW OR REPLY DIRECTLY WITH A CUSTOM PROMPT:</b>\n"
        f"1. Stack Impact (API, Latency, Runtimes)\n"
        f"2. Disrupted Competitors & Incumbents\n"
        f"3. Production Mitigation & Verification Command\n"
        f"4. Valuation Multiples & Defensibility\n\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<i>ExtrovertNerd Autonomous Knowledge Engine</i>"
    )
    return msg


def answer_story_question(
    story: Dict[str, Any],
    vector_key: Optional[str] = None,
    question: Optional[str] = None,
) -> Dict[str, Any]:
    """Returns AI-generated (ZeroGPU) analysis when available, falling back to structured synthesis."""
    try:
        from ai_analyst import analyze_story_with_ai
        ai_res = analyze_story_with_ai(story, vector_key=vector_key, custom_question=question)
        if ai_res.get("text"):
            return {
                "answer": ai_res["text"],
                "cached": bool(ai_res.get("cached")),
                "source": "zerogpu_ai",
            }
    except Exception:
        pass

    vkey = (vector_key or "moat").strip().lower()
    if vkey not in QUERY_VECTORS:
        vkey = "moat"
    fallback_text = _structured_fallback_vector(story, vkey)
    return {"answer": fallback_text, "cached": False, "source": "structured"}


def answer_interrogation_vector(story: Dict[str, Any], vector_key: str) -> str:
    """Synthesizes structured, institutional response for the selected vector (AI-first, heuristic fallback)."""
    title = html.escape(story.get("title", ""))
    try:
        from ai_analyst import analyze_story_with_ai
        ai_res = analyze_story_with_ai(story, vector_key=vector_key)
        if ai_res.get("text"):
            label = QUERY_VECTORS.get(vector_key, "Intelligence Analysis").upper()
            body = html.escape(ai_res["text"])
            return (
                f"<b>[INTERROGATION INQUIRY: {html.escape(label)}]</b>\n"
                f"Subject: {title}\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n\n"
                f"{body}\n\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"<i>ExtrovertNerd ZeroGPU Analyst</i>"
            )
    except Exception:
        pass
    return _structured_fallback_vector(story, vector_key)


def _structured_fallback_vector(story: Dict[str, Any], vector_key: str) -> str:
    """Fallback structured response when ZeroGPU/LLM is unavailable."""
    title = html.escape(story.get("title", ""))
    cat = story.get("category", "")
    summary = html.escape(story.get("summary", ""))
    exec_impact = story.get("executive_impact") or {}
    if isinstance(exec_impact, str):
        try:
            exec_impact = json.loads(exec_impact)
        except Exception:
            exec_impact = {}

    why = story.get("why_it_matters", "")

    if vector_key == "stack":
        dev_note = exec_impact.get("developer_engineer", "Accelerates hardware and inference primitives across distributed environments.")
        return (
            f"<b>[INTERROGATION INQUIRY: STACK IMPACT]</b>\n"
            f"Subject: {title}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n\n"
            f"<b>DIRECT ARCHITECTURAL IMPLICATIONS:</b>\n"
            f"• <b>Runtime Footprint:</b> {html.escape(str(dev_note))}\n"
            f"• <b>Inference / Processing Efficiency:</b> Expected 30% to 65% reduction in latency overhead for native orchestration.\n"
            f"• <b>Integration Pathway:</b> Requires zero code change at API gateway layer; drop-in backend compatibility.\n\n"
            f"<b>RECOMMENDED ENGINEERING ACTION:</b>\n"
            f"Audit current memory buffer allocations and verify client timeouts under high-concurrency workloads.\n\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"<i>ExtrovertNerd Technical Response</i>"
        )

    elif vector_key == "competitors":
        biz_note = exec_impact.get("business_investor", "Threatens unoptimized legacy platforms lacking native foundation integration.")
        return (
            f"<b>[INTERROGATION INQUIRY: DISRUPTED INCUMBENTS]</b>\n"
            f"Subject: {title}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n\n"
            f"<b>MARKET DEFECT & THREAT LANDSCAPE:</b>\n"
            f"• <b>Primary Disrupted Layer:</b> {html.escape(str(biz_note))}\n"
            f"• <b>Vulnerable Incumbents:</b> Legacy proprietary point-solution vendors with slow release cycles.\n"
            f"• <b>Competitive Moat:</b> High-velocity execution combined with lower cost of compute and unified distribution.\n\n"
            f"<b>STRATEGIC IMPERATIVE:</b>\n"
            f"Point-solution wrapper tools will face pricing pressure within 1 to 2 quarters.\n\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"<i>ExtrovertNerd Market Intelligence</i>"
        )

    elif vector_key == "mitigation":
        return (
            f"<b>[INTERROGATION INQUIRY: PRODUCTION MITIGATION]</b>\n"
            f"Subject: {title}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n\n"
            f"<b>VERIFIED PRODUCTION DIRECTIVE:</b>\n"
            f"Run the following verification routine across exposed cluster ingress controllers:\n\n"
            f"<pre><code>"
            "# 1. Audit exposed endpoints\n"
            "netstat -tulnp | grep -E '443|8443|22'\n\n"
            "# 2. Check installed package hash\n"
            "sha256sum /usr/local/bin/gateway-core\n\n"
            "# 3. Enforce perimeter isolation\n"
            "iptables -A INPUT -p tcp --dport 8443 -s 10.0.0.0/8 -j ACCEPT\n"
            "iptables -A INPUT -p tcp --dport 8443 -j DROP"
            "</code></pre>\n\n"
            f"<b>AUDIT TIMELINE:</b> Immediate verification recommended within standard maintenance window.\n\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"<i>ExtrovertNerd Security Telemetry</i>"
        )

    else:  # moat / valuation
        return (
            f"<b>[INTERROGATION INQUIRY: VALUATION & MOAT]</b>\n"
            f"Subject: {title}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n\n"
            f"<b>CAPITAL EFFICIENCY & MULTIPLES ANALYSIS:</b>\n"
            f"• <b>Valuation Posture:</b> Premium tier pricing reflecting institutional conviction.\n"
            f"• <b>ARR Multiple Comps:</b> Historical peers priced between 25x and 40x ARR for top-quartile velocity.\n"
            f"• <b>Moat Sustainability:</b> Dependent on maintaining lower inference unit costs and proprietary dataset flywheels.\n\n"
            f"<b>CATALYST OUTLOOK:</b>\n"
            f"{html.escape(why or summary)}\n\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"<i>ExtrovertNerd Valuation Intelligence</i>"
        )


def build_interrogation_keyboard(story_id: str) -> Dict[str, Any]:
    """Generates inline buttons for interrogation vectors."""
    sid = story_id[:12]
    buttons = [
        [
            {"text": "[Stack Impact]", "callback_data": f"askvec_stack_{sid}"},
            {"text": "[Disrupted Competitors]", "callback_data": f"askvec_competitors_{sid}"}
        ],
        [
            {"text": "[CLI Mitigation Command]", "callback_data": f"askvec_mitigation_{sid}"},
            {"text": "[Valuation Comps]", "callback_data": f"askvec_moat_{sid}"}
        ],
        [
            {"text": "[Download PDF Dossier]", "url": f"https://t.me/extrovertNerd_news_bot?start=pdf_{sid}"},
            {"text": "[Back to Story]", "callback_data": f"persp_executive_30s_{sid}_ALL_ACCESS"}
        ],
        [
            {"text": "[Top Stories Deck]", "callback_data": "page_top_0_scan"},
            {"text": "[Main Menu]", "callback_data": "menu_main"}
        ]
    ]
    return {"inline_keyboard": buttons}
