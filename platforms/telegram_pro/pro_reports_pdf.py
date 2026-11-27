"""
ExtrovertNerd Pro Intelligence Reports PDF Suite
Generates decision-grade multi-story PDF deliverables for Pro subscribers:
1. Company / Competitor Battlecard PDF
2. Venture & M&A Deal Flow Report PDF ("Follow the Money")
3. CTO & Security Threat Advisory Brief PDF
4. Executive Intelligence Digest & Custom Watchlist Briefing PDF

STRICT DESIGN: Zero emojis, ExtrovertNerd Terminal palette (#171916 ink, #e85d35 accent, #f7f7f4 paper).
"""

import os
import hashlib
from datetime import datetime
from typing import Dict, Any, List, Optional
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    PageBreak,
    HRFlowable,
)

from config import DATA_DIR
from vault import get_db_connection, _dedupe_story_rows
from platforms.telegram_pro.pdf_dossier_generator import (
    INK,
    PAPER,
    SURFACE,
    MUTED,
    LINE,
    ACCENT,
    SAGE_BG,
    _safe_text,
    _parse_json_field,
)

PRO_REPORTS_DIR = os.path.join(DATA_DIR, "exports", "pro_reports")
os.makedirs(PRO_REPORTS_DIR, exist_ok=True)


def _get_styles():
    base = getSampleStyleSheet()
    return {
        "banner_title": ParagraphStyle(
            "ProBannerTitle", parent=base["Normal"],
            fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=colors.white,
        ),
        "banner_sub": ParagraphStyle(
            "ProBannerSub", parent=base["Normal"],
            fontName="Courier", fontSize=7.5, leading=10, textColor=colors.HexColor("#C5C7BE"),
        ),
        "eyebrow": ParagraphStyle(
            "ProEyebrow", parent=base["Normal"],
            fontName="Courier-Bold", fontSize=8, leading=11, textColor=ACCENT, spaceAfter=4,
        ),
        "title": ParagraphStyle(
            "ProTitle", parent=base["Normal"],
            fontName="Helvetica-Bold", fontSize=18, leading=23, textColor=INK, spaceAfter=10,
        ),
        "h1": ParagraphStyle(
            "ProH1", parent=base["Normal"],
            fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=INK,
            spaceBefore=10, spaceAfter=5,
        ),
        "body": ParagraphStyle(
            "ProBody", parent=base["Normal"],
            fontName="Helvetica", fontSize=9.2, leading=13.5, textColor=colors.HexColor("#2D302A"),
            spaceAfter=6,
        ),
        "cell": ParagraphStyle(
            "ProCell", parent=base["Normal"],
            fontName="Helvetica", fontSize=8.3, leading=11, textColor=INK,
        ),
        "cell_bold": ParagraphStyle(
            "ProCellBold", parent=base["Normal"],
            fontName="Courier-Bold", fontSize=7.5, leading=10, textColor=MUTED,
        ),
        "mono": ParagraphStyle(
            "ProMono", parent=base["Normal"],
            fontName="Courier", fontSize=7.5, leading=10.5, textColor=MUTED,
        ),
    }


def _header_banner(title_text: str, ref_label: str, st: Dict[str, ParagraphStyle]) -> Table:
    banner = Table(
        [[Paragraph(title_text, st["banner_title"]), Paragraph(ref_label, st["banner_sub"])]],
        colWidths=[340, 188],
    )
    banner.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), INK),
        ("LINEBELOW", (0, 0), (-1, -1), 2.5, ACCENT),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (1, 0), (1, 0), "RIGHT"),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 9),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
    ]))
    return banner


def _footer_elements(report_key: str, st: Dict[str, ParagraphStyle]) -> List[Any]:
    now_date = datetime.now().strftime("%d %B %Y").upper()
    sig = hashlib.sha256(f"{report_key}_{now_date}".encode()).hexdigest()[:24].upper()
    return [
        Spacer(1, 14),
        HRFlowable(width="100%", thickness=0.8, color=LINE, spaceAfter=7),
        Paragraph(
            f"<b>AUDIT SIGNATURE:</b> SHA256:{sig} &nbsp;|&nbsp; <b>ISSUED BY:</b> EXTROVERTNERD PRO RESEARCH<br/>"
            f"<b>DATE:</b> {now_date} &nbsp;|&nbsp; <b>REPOSITORY:</b> tech_vault.db &nbsp;|&nbsp; <b>WIRE:</b> @extrovertNerd_news_bot",
            st["mono"],
        ),
    ]


def generate_battlecard_pdf(entity: str, limit: int = 12, output_path: Optional[str] = None) -> str:
    """Generates a multi-story Company / Competitor Battlecard PDF."""
    clean_entity = entity.strip()
    if not clean_entity:
        raise ValueError("Entity name is required.")

    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT * FROM stories
        WHERE primary_entity LIKE ? OR title LIKE ? OR summary LIKE ?
        ORDER BY virality_score DESC, harvested_at DESC
        LIMIT ?
        """,
        (f"%{clean_entity}%", f"%{clean_entity}%", f"%{clean_entity}%", limit * 2),
    )
    stories = _dedupe_story_rows([dict(r) for r in cur.fetchall()])[:limit]
    conn.close()

    slug = "".join(ch if ch.isalnum() else "_" for ch in clean_entity.lower()).strip("_")[:32] or "entity"
    if not output_path:
        output_path = os.path.join(PRO_REPORTS_DIR, f"ExtrovertNerd_Battlecard_{slug}.pdf")

    st = _get_styles()
    doc = SimpleDocTemplate(output_path, pagesize=letter, rightMargin=42, leftMargin=42, topMargin=40, bottomMargin=38)
    elements: List[Any] = []

    avg_score = round(sum(int(s.get("virality_score") or 0) for s in stories) / len(stories), 1) if stories else 0
    all_metrics: List[str] = []
    all_tags: List[str] = []
    all_people: List[str] = []
    for s in stories:
        for m in _parse_json_field(s.get("metrics"), []):
            if str(m) not in all_metrics:
                all_metrics.append(str(m))
        for t in _parse_json_field(s.get("tech_tags"), []):
            if str(t) not in all_tags:
                all_tags.append(str(t))
        for p in _parse_json_field(s.get("key_people"), []):
            if str(p) not in all_people:
                all_people.append(str(p))

    elements.append(_header_banner("EXTROVERTNERD // COMPETITOR BATTLECARD", f"ENTITY: {xml_escape(clean_entity.upper())}", st))
    elements.append(Spacer(1, 12))
    elements.append(Paragraph("INSTITUTIONAL ENTITY DOSSIER // PRO INTELLIGENCE", st["eyebrow"]))
    elements.append(Paragraph(f"{_safe_text(clean_entity)} — Strategic Battlecard &amp; Signal Audit", st["title"]))

    summary_table = Table(
        [
            [
                Paragraph("SIGNALS INDEXED", st["cell_bold"]),
                Paragraph(f"<b>{len(stories)}</b> verified records", st["cell"]),
                Paragraph("AVG CONVICTION", st["cell_bold"]),
                Paragraph(f"<b>{avg_score}/100</b>", st["cell"]),
            ],
            [
                Paragraph("KEY PEOPLE", st["cell_bold"]),
                Paragraph(", ".join(_safe_text(p) for p in all_people[:5]) or "Tracked across wire", st["cell"]),
                Paragraph("TECH STACK / TAGS", st["cell_bold"]),
                Paragraph(", ".join(_safe_text(t) for t in all_tags[:6]) or "Multi-vertical", st["cell"]),
            ],
        ],
        colWidths=[104, 160, 108, 156],
    )
    summary_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), PAPER),
        ("BOX", (0, 0), (-1, -1), 0.75, LINE),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, LINE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
    ]))
    elements.append(summary_table)
    elements.append(Spacer(1, 10))

    elements.append(Paragraph("1. EXTRACTED QUANTITATIVE METRICS", st["h1"]))
    if all_metrics:
        elements.append(Paragraph(" &nbsp;|&nbsp; ".join(f"<b>{_safe_text(m)}</b>" for m in all_metrics[:10]), st["body"]))
    else:
        elements.append(Paragraph("No quantitative dollar or benchmark figures extracted across recent signals.", st["body"]))

    elements.append(Paragraph("2. RECENT MOVES &amp; COMPETITIVE TIMELINE", st["h1"]))
    if stories:
        rows = [[Paragraph("SCORE", st["cell_bold"]), Paragraph("DATE / SOURCE", st["cell_bold"]), Paragraph("INTELLIGENCE SIGNAL &amp; IMPACT", st["cell_bold"])]]
        for s in stories[:10]:
            dt = str(s.get("harvested_at") or "")[:10]
            src = _safe_text(s.get("source"), "Wire")
            ttl = _safe_text(s.get("title"), "")
            why = _safe_text(s.get("why_it_matters"), "")
            cell_html = f"<b>{ttl}</b>" + (f"<br/><font color='#686B62'>{why[:150]}</font>" if why else "")
            rows.append([
                Paragraph(f"<b>{int(s.get('virality_score') or 0)}/100</b>", st["cell"]),
                Paragraph(f"{xml_escape(dt)}<br/>{src}", st["cell"]),
                Paragraph(cell_html, st["cell"]),
            ])
        tbl = Table(rows, colWidths=[56, 118, 354])
        tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), SAGE_BG),
            ("BACKGROUND", (0, 1), (-1, -1), SURFACE),
            ("BOX", (0, 0), (-1, -1), 0.7, LINE),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, LINE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ]))
        elements.append(tbl)
    else:
        elements.append(Paragraph(f"No intelligence records currently indexed for '{_safe_text(clean_entity)}'.", st["body"]))

    elements.extend(_footer_elements(f"battlecard_{slug}", st))
    doc.build(elements)
    return output_path


def generate_dealflow_pdf(limit: int = 18, output_path: Optional[str] = None) -> str:
    """Generates a Venture & M&A Deal Flow PDF ('Follow the Money')."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT * FROM stories
        WHERE category LIKE '%Business%'
           OR category LIKE '%Venture%'
           OR title LIKE '%raises%'
           OR title LIKE '%funding%'
           OR title LIKE '%Series %'
           OR title LIKE '%valuation%'
           OR title LIKE '%acquires%'
           OR title LIKE '%IPO%'
           OR metrics LIKE '%$%'
        ORDER BY virality_score DESC, harvested_at DESC
        LIMIT ?
        """,
        (limit * 3,),
    )
    deals = _dedupe_story_rows([dict(r) for r in cur.fetchall()])[:limit]
    conn.close()

    if not output_path:
        output_path = os.path.join(PRO_REPORTS_DIR, "ExtrovertNerd_DealFlow_Report.pdf")

    st = _get_styles()
    doc = SimpleDocTemplate(output_path, pagesize=letter, rightMargin=42, leftMargin=42, topMargin=40, bottomMargin=38)
    elements: List[Any] = [
        _header_banner("EXTROVERTNERD // VENTURE & M&A DEAL FLOW", f"SIGNALS: {len(deals)}", st),
        Spacer(1, 12),
        Paragraph("FOLLOW THE MONEY // CAPITAL & VALUATION TRACKER", st["eyebrow"]),
        Paragraph("Venture Funding, M&amp;A &amp; Capital Allocation Report", st["title"]),
        Paragraph(
            "Structured rollup of startup rounds, M&amp;A activity, and capital deployments tracked across the ExtrovertNerd intelligence vault.",
            st["body"],
        ),
        Spacer(1, 6),
    ]

    if deals:
        rows = [[
            Paragraph("SCORE", st["cell_bold"]),
            Paragraph("METRICS / AMOUNT", st["cell_bold"]),
            Paragraph("DEAL HEADLINE &amp; SOURCE", st["cell_bold"]),
        ]]
        for d in deals:
            m_list = [str(m) for m in _parse_json_field(d.get("metrics"), []) if "$" in str(m) or "%" in str(m) or "B" in str(m) or "M" in str(m)]
            m_text = ", ".join(_safe_text(x) for x in m_list[:3]) or "Undisclosed"
            src = _safe_text(d.get("source"), "Wire")
            ttl = _safe_text(d.get("title"), "")
            rows.append([
                Paragraph(f"<b>{int(d.get('virality_score') or 0)}/100</b>", st["cell"]),
                Paragraph(f"<b>{m_text}</b>", st["cell"]),
                Paragraph(f"{ttl}<br/><font color='#686B62'>{src}</font>", st["cell"]),
            ])
        tbl = Table(rows, colWidths=[54, 126, 348])
        tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), SAGE_BG),
            ("BACKGROUND", (0, 1), (-1, -1), SURFACE),
            ("BOX", (0, 0), (-1, -1), 0.7, LINE),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, LINE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ]))
        elements.append(tbl)
    else:
        elements.append(Paragraph("No recent funding or M&A signals indexed yet.", st["body"]))

    elements.extend(_footer_elements("dealflow_report", st))
    doc.build(elements)
    return output_path


def generate_security_brief_pdf(limit: int = 15, output_path: Optional[str] = None) -> str:
    """Generates a CTO & Security Threat Advisory Brief PDF."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT * FROM stories
        WHERE category LIKE '%Security%'
           OR category LIKE '%Cyber%'
           OR title LIKE '%CVE-%'
           OR title LIKE '%vulnerability%'
           OR title LIKE '%breach%'
           OR title LIKE '%ransomware%'
           OR title LIKE '%zero-day%'
        ORDER BY virality_score DESC, harvested_at DESC
        LIMIT ?
        """,
        (limit * 3,),
    )
    threats = _dedupe_story_rows([dict(r) for r in cur.fetchall()])[:limit]
    conn.close()

    if not output_path:
        output_path = os.path.join(PRO_REPORTS_DIR, "ExtrovertNerd_Security_Threat_Brief.pdf")

    st = _get_styles()
    doc = SimpleDocTemplate(output_path, pagesize=letter, rightMargin=42, leftMargin=42, topMargin=40, bottomMargin=38)
    elements: List[Any] = [
        _header_banner("EXTROVERTNERD // CTO & SECURITY THREAT BRIEF", f"ADVISORIES: {len(threats)}", st),
        Spacer(1, 12),
        Paragraph("SECURITY OPERATIONS // VULNERABILITY & BREACH ADVISORY", st["eyebrow"]),
        Paragraph("Critical Threats, CVEs &amp; Infrastructure Exposure Brief", st["title"]),
        Paragraph(
            "Prioritized cybersecurity advisories, CVEs, and engineering mitigation guidance from the ExtrovertNerd vault.",
            st["body"],
        ),
        Spacer(1, 6),
    ]

    if threats:
        rows = [[
            Paragraph("SCORE", st["cell_bold"]),
            Paragraph("SOURCE / TAGS", st["cell_bold"]),
            Paragraph("THREAT ADVISORY &amp; MITIGATION", st["cell_bold"]),
        ]]
        for t in threats:
            src = _safe_text(t.get("source"), "Security Wire")
            ttl = _safe_text(t.get("title"), "")
            why = _safe_text(t.get("why_it_matters"), "Audit affected dependencies and apply vendor patches immediately.")
            rows.append([
                Paragraph(f"<b>{int(t.get('virality_score') or 0)}/100</b>", st["cell"]),
                Paragraph(src, st["cell"]),
                Paragraph(f"<b>{ttl}</b><br/><font color='#686B62'>{why[:160]}</font>", st["cell"]),
            ])
        tbl = Table(rows, colWidths=[54, 110, 364])
        tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), SAGE_BG),
            ("BACKGROUND", (0, 1), (-1, -1), SURFACE),
            ("BOX", (0, 0), (-1, -1), 0.7, LINE),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, LINE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ]))
        elements.append(tbl)
    else:
        elements.append(Paragraph("No critical threat advisories indexed yet.", st["body"]))

    elements.extend(_footer_elements("security_brief", st))
    doc.build(elements)
    return output_path


def generate_executive_digest_pdf(
    limit: int = 12,
    watchlist_keywords: Optional[List[str]] = None,
    output_path: Optional[str] = None,
) -> str:
    """Generates a multi-signal Executive Briefing PDF (or Custom Watchlist Briefing PDF)."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM stories ORDER BY virality_score DESC, harvested_at DESC LIMIT ?", (limit * 8,))
    all_rows = _dedupe_story_rows([dict(r) for r in cur.fetchall()])
    conn.close()

    clean_kw = [k.strip() for k in (watchlist_keywords or []) if k and k.strip()]
    if clean_kw:
        matched = []
        for s in all_rows:
            hay = f"{s.get('title', '')} {s.get('summary', '')} {s.get('primary_entity', '')} {s.get('category', '')}".lower()
            if any(kw.lower() in hay for kw in clean_kw):
                matched.append(s)
        selected = matched[:limit]
        is_watchlist = True
    else:
        selected = all_rows[:limit]
        is_watchlist = False

    if not output_path:
        fname = "ExtrovertNerd_Watchlist_Briefing.pdf" if is_watchlist else "ExtrovertNerd_Executive_Digest.pdf"
        output_path = os.path.join(PRO_REPORTS_DIR, fname)

    st = _get_styles()
    doc = SimpleDocTemplate(output_path, pagesize=letter, rightMargin=42, leftMargin=42, topMargin=40, bottomMargin=38)
    header_label = "CUSTOM WATCHLIST BRIEFING" if is_watchlist else "EXECUTIVE INTELLIGENCE DIGEST"
    sub_label = f"KEYWORDS: {len(clean_kw)}" if is_watchlist else f"TOP {len(selected)} SIGNALS"
    title_text = (
        f"Custom Watchlist Briefing: {', '.join(_safe_text(k) for k in clean_kw[:5])}"
        if is_watchlist
        else "Executive Technology Intelligence Briefing"
    )

    elements: List[Any] = [
        _header_banner(f"EXTROVERTNERD // {header_label}", sub_label, st),
        Spacer(1, 12),
        Paragraph("PRO DELIVERABLE // CURATED MULTI-SIGNAL SYNTHESIS", st["eyebrow"]),
        Paragraph(title_text, st["title"]),
        Paragraph(
            "Board-ready synthesis of the highest-conviction signals, strategic takeaways, and quantitative benchmarks from tech_vault.db.",
            st["body"],
        ),
        Spacer(1, 6),
    ]

    if selected:
        for idx, s in enumerate(selected, 1):
            if idx == 7:
                elements.append(PageBreak())
                elements.append(_header_banner(f"EXTROVERTNERD // {header_label} (CONT.)", "PAGE 2", st))
                elements.append(Spacer(1, 10))
            cat = _safe_text(s.get("category"), "Tech")
            src = _safe_text(s.get("source"), "Wire")
            ttl = _safe_text(s.get("title"), "")
            why = _safe_text(s.get("why_it_matters") or s.get("summary"), "")
            score = int(s.get("virality_score") or 0)
            block = Table(
                [[
                    Paragraph(
                        f"<font color='#E85D35'><b>#{idx:02d}</b></font> &nbsp; <font color='#686B62'>[{cat.upper()} · {score}/100 · {src}]</font><br/>"
                        f"<b>{ttl}</b><br/>"
                        f"<font color='#4B5B3B'>Impact:</font> {why[:220]}",
                        st["cell"],
                    )
                ]],
                colWidths=[528],
            )
            block.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), SURFACE),
                ("BOX", (0, 0), (-1, -1), 0.6, LINE),
                ("LINEBEFORE", (0, 0), (0, -1), 2.5, ACCENT if score >= 80 else LINE),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 9),
                ("RIGHTPADDING", (0, 0), (-1, -1), 9),
            ]))
            elements.append(block)
            elements.append(Spacer(1, 6))
    else:
        elements.append(Paragraph("No signals matched the requested criteria yet.", st["body"]))

    elements.extend(_footer_elements("watchlist_digest" if is_watchlist else "exec_digest", st))
    doc.build(elements)
    return output_path
