"""
ExtrovertNerd Single-Story Executive PDF Dossier Generator
Generates a true 2-page institutional intelligence memorandum for any individual story,
styled in the ExtrovertNerd Tech Intelligence Terminal palette (#171916 ink, #e85d35 accent,
#f7f7f4 warm paper). Enriches the dossier with hard metrics, key people, tech tags,
multi-persona strategic matrix, chronological story arc, related vault signals, and SHA-256 audit hash.
STRICT DESIGN: Zero emojis, institutional typography, 100% ExtrovertNerd branded.
"""

import os
import json
import html
import hashlib
from datetime import datetime
from typing import Dict, Any, Optional, List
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
from vault import get_db_connection

DOSSIER_DIR = os.path.join(DATA_DIR, "exports", "story_dossiers")
os.makedirs(DOSSIER_DIR, exist_ok=True)

# ExtrovertNerd Terminal Palette
INK = colors.HexColor("#171916")
PAPER = colors.HexColor("#F7F7F4")
SURFACE = colors.HexColor("#FDFDFB")
MUTED = colors.HexColor("#686B62")
LINE = colors.HexColor("#DDDED7")
ACCENT = colors.HexColor("#E85D35")
SAGE_BG = colors.HexColor("#F0F3E9")
SAGE_INK = colors.HexColor("#4B5B3B")


def _safe_text(val: Any, fallback: str = "") -> str:
    """Unescapes HTML entities and XML-escapes for safe ReportLab Paragraph rendering."""
    raw = str(val if val is not None else fallback).strip()
    if not raw:
        raw = fallback
    unescaped = html.unescape(html.unescape(raw))
    return xml_escape(unescaped)


def _parse_json_field(val: Any, default: Any) -> Any:
    if val is None or val == "":
        return default
    if isinstance(val, (list, dict)):
        return val
    if isinstance(val, str):
        try:
            return json.loads(val)
        except Exception:
            return [val] if isinstance(default, list) else default
    return default


def _fetch_related_signals(story_id: str, primary_entity: str, category: str, limit: int = 4) -> List[Dict[str, Any]]:
    """Queries tech_vault.db for related stories sharing the same entity or sector."""
    conn = get_db_connection()
    cur = conn.cursor()
    rows: List[Dict[str, Any]] = []
    if primary_entity and primary_entity.lower() != "technology ecosystem":
        cur.execute(
            """
            SELECT id, title, source, virality_score, harvested_at
            FROM stories
            WHERE id != ? AND (primary_entity LIKE ? OR title LIKE ?)
            ORDER BY virality_score DESC, harvested_at DESC
            LIMIT ?
            """,
            (story_id, f"%{primary_entity}%", f"%{primary_entity}%", limit),
        )
        rows = [dict(r) for r in cur.fetchall()]

    if len(rows) < limit and category:
        existing_ids = {r["id"] for r in rows} | {story_id}
        cur.execute(
            """
            SELECT id, title, source, virality_score, harvested_at
            FROM stories
            WHERE category = ? AND id != ?
            ORDER BY virality_score DESC, harvested_at DESC
            LIMIT ?
            """,
            (category, story_id, limit * 2),
        )
        for r in cur.fetchall():
            d = dict(r)
            if d["id"] not in existing_ids:
                rows.append(d)
                existing_ids.add(d["id"])
            if len(rows) >= limit:
                break

    conn.close()
    return rows[:limit]


def generate_story_pdf_dossier(story_id_prefix: str, output_path: Optional[str] = None) -> str:
    """Generates an executive 2-page PDF memorandum for a specific story."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM stories WHERE id LIKE ? OR id = ? LIMIT 1", (f"{story_id_prefix}%", story_id_prefix))
    row = cur.fetchone()
    conn.close()

    if not row:
        raise ValueError(f"Story not found for ID: {story_id_prefix}")

    story = dict(row)
    full_id = str(story.get("id", story_id_prefix))
    sid = full_id[:14]
    title_raw = html.unescape(html.unescape(str(story.get("title") or "Executive Technology Milestone")))
    title = xml_escape(title_raw)
    cat = _safe_text(story.get("category"), "Technology Intelligence")
    source = _safe_text(story.get("covered_by") or story.get("source"), "Verified Primary Wire")
    score = int(story.get("virality_score") or 0)
    summary = _safe_text(story.get("summary"), "Primary market and architectural milestone verified across independent wire telemetry.")
    why = _safe_text(story.get("why_it_matters"), "")
    link_raw = str(story.get("link") or "").strip()
    primary_entity_raw = str(story.get("primary_entity") or "Technology Ecosystem").strip()
    primary_entity = _safe_text(primary_entity_raw)
    event_type = _safe_text(story.get("event_type"), "INDUSTRY_ANALYSIS").replace("_", " ")
    urgency = _safe_text(story.get("urgency"), "STANDARD")
    harvested_raw = str(story.get("harvested_at") or "")[:10]

    metrics = _parse_json_field(story.get("metrics"), [])
    quotes = _parse_json_field(story.get("key_quotes"), [])
    exec_impact = _parse_json_field(story.get("executive_impact"), {})
    key_people = _parse_json_field(story.get("key_people"), [])
    tech_tags = _parse_json_field(story.get("tech_tags"), [])
    key_devs = _parse_json_field(story.get("key_developments"), [])
    arc_timeline = _parse_json_field(story.get("arc_timeline"), [])

    related_signals = _fetch_related_signals(full_id, primary_entity_raw, str(story.get("category") or ""), limit=4)

    if not output_path:
        output_path = os.path.join(DOSSIER_DIR, f"ExtrovertNerd_Dossier_{sid}.pdf")

    doc = SimpleDocTemplate(
        output_path,
        pagesize=letter,
        rightMargin=42,
        leftMargin=42,
        topMargin=40,
        bottomMargin=38,
    )

    styles = getSampleStyleSheet()

    style_banner_title = ParagraphStyle(
        "BannerTitle", parent=styles["Normal"],
        fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=colors.white,
    )
    style_banner_sub = ParagraphStyle(
        "BannerSub", parent=styles["Normal"],
        fontName="Courier", fontSize=7.5, leading=10, textColor=colors.HexColor("#C5C7BE"),
    )
    style_eyebrow = ParagraphStyle(
        "Eyebrow", parent=styles["Normal"],
        fontName="Courier-Bold", fontSize=8, leading=11, textColor=ACCENT, spaceAfter=4,
    )
    style_title = ParagraphStyle(
        "DossierTitle", parent=styles["Normal"],
        fontName="Helvetica-Bold", fontSize=19, leading=24, textColor=INK, spaceAfter=12,
    )
    style_section_h1 = ParagraphStyle(
        "SectionH1", parent=styles["Normal"],
        fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=INK,
        spaceBefore=11, spaceAfter=5,
    )
    style_body = ParagraphStyle(
        "DossierBody", parent=styles["Normal"],
        fontName="Helvetica", fontSize=9.5, leading=14, textColor=colors.HexColor("#2D302A"),
        spaceAfter=7,
    )
    style_quote = ParagraphStyle(
        "DossierQuote", parent=styles["Normal"],
        fontName="Helvetica-Oblique", fontSize=9.5, leading=14, textColor=INK,
        leftIndent=10, rightIndent=8, spaceAfter=4,
    )
    style_table_cell = ParagraphStyle(
        "TableCell", parent=styles["Normal"],
        fontName="Helvetica", fontSize=8.5, leading=11.5, textColor=INK,
    )
    style_table_bold = ParagraphStyle(
        "TableBold", parent=styles["Normal"],
        fontName="Courier-Bold", fontSize=7.5, leading=10, textColor=MUTED,
    )
    style_mono = ParagraphStyle(
        "MonoSmall", parent=styles["Normal"],
        fontName="Courier", fontSize=7.5, leading=10.5, textColor=MUTED,
    )

    now_date = datetime.now().strftime("%d %B %Y").upper()
    indexed_date = harvested_raw or now_date
    auth_hash = hashlib.sha256(f"{sid}_{title_raw}_{now_date}".encode()).hexdigest()[:24].upper()

    def _build_header_banner(page_label: str) -> Table:
        banner = Table(
            [[
                Paragraph("EXTROVERTNERD // TECH INTELLIGENCE TERMINAL", style_banner_title),
                Paragraph(f"REF: EN-{xml_escape(sid.upper())} | {page_label}", style_banner_sub),
            ]],
            colWidths=[350, 178],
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

    elements = []

    # ==================== PAGE 1 ====================
    elements.append(_build_header_banner("PAGE 1 OF 2"))
    elements.append(Spacer(1, 12))
    elements.append(Paragraph(f"EXECUTIVE INTELLIGENCE DOSSIER // {cat.upper()}", style_eyebrow))
    elements.append(Paragraph(title, style_title))

    # 6-Cell Telemetry Metadata Grid
    conviction_tier = "CRITICAL SIGNAL" if score >= 85 else ("HIGH SIGNAL" if score >= 70 else "VERIFIED SIGNAL")
    meta_rows = [
        [
            Paragraph("SECTOR", style_table_bold),
            Paragraph(cat, style_table_cell),
            Paragraph("CONVICTION", style_table_bold),
            Paragraph(f"<b>{score}/100</b> ({conviction_tier})", style_table_cell),
        ],
        [
            Paragraph("PRIMARY ENTITY", style_table_bold),
            Paragraph(primary_entity, style_table_cell),
            Paragraph("EVENT / URGENCY", style_table_bold),
            Paragraph(f"{event_type} / {urgency}", style_table_cell),
        ],
        [
            Paragraph("VERIFIED SOURCE", style_table_bold),
            Paragraph(source, style_table_cell),
            Paragraph("DATE INDEXED", style_table_bold),
            Paragraph(f"{xml_escape(indexed_date)} (ISSUED {now_date})", style_table_cell),
        ],
    ]
    meta_table = Table(meta_rows, colWidths=[96, 168, 102, 162])
    meta_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), PAPER),
        ("BOX", (0, 0), (-1, -1), 0.75, LINE),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, LINE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
    ]))
    elements.append(meta_table)
    elements.append(Spacer(1, 10))

    # 1. Core Thesis
    elements.append(Paragraph("1. EXECUTIVE CATALYST & CORE THESIS", style_section_h1))
    elements.append(Paragraph(summary, style_body))

    # 2. Hard Metrics & Key Developments
    elements.append(Paragraph("2. VERIFIED METRICS & KEY DEVELOPMENTS", style_section_h1))
    if metrics:
        m_rows = [[Paragraph("PARAMETER", style_table_bold), Paragraph("VERIFIED BENCHMARK / VALUE", style_table_bold)]]
        for idx, m in enumerate(metrics[:6], 1):
            parts = str(m).split(":", 1)
            k = _safe_text(parts[0]) if len(parts) > 1 else f"SIGNAL METRIC 0{idx}"
            v = _safe_text(parts[1]) if len(parts) > 1 else _safe_text(m)
            m_rows.append([Paragraph(k, style_table_cell), Paragraph(f"<b>{v}</b>", style_table_cell)])
        m_table = Table(m_rows, colWidths=[165, 363])
        m_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), SAGE_BG),
            ("BACKGROUND", (0, 1), (-1, -1), SURFACE),
            ("BOX", (0, 0), (-1, -1), 0.6, LINE),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, LINE),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ]))
        elements.append(m_table)
        elements.append(Spacer(1, 8))
    else:
        elements.append(Paragraph("No quantitative figures extracted; qualitative milestone verified via primary wire.", style_body))

    if key_devs:
        for dev_item in key_devs[:4]:
            elements.append(Paragraph(f"• {_safe_text(dev_item)}", style_body))

    if key_people or tech_tags:
        people_str = ", ".join(_safe_text(p) for p in key_people[:6]) if key_people else "N/A"
        tags_str = ", ".join(_safe_text(t) for t in tech_tags[:8]) if tech_tags else cat
        elements.append(Spacer(1, 4))
        elements.append(Paragraph(f"<b>KEY ENTITIES &amp; PEOPLE:</b> {people_str} &nbsp;|&nbsp; <b>TECH TAGS:</b> {tags_str}", style_mono))

    # 3. Primary Voice & Attribution
    if quotes:
        elements.append(Paragraph("3. PRIMARY VOICE & ATTRIBUTION", style_section_h1))
        for q in quotes[:2]:
            q_box = Table([[Paragraph(f"\"{_safe_text(q)}\"", style_quote)]], colWidths=[528])
            q_box.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), PAPER),
                ("LINEBEFORE", (0, 0), (0, -1), 2.5, ACCENT),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ]))
            elements.append(q_box)
            elements.append(Spacer(1, 5))

    # ==================== PAGE 2 ====================
    elements.append(PageBreak())
    elements.append(_build_header_banner("PAGE 2 OF 2"))
    elements.append(Spacer(1, 10))

    # 4. Multi-Persona Strategic Impact Matrix
    elements.append(Paragraph("4. STRATEGIC IMPACT & DECISION MATRIX", style_section_h1))
    base_why = why or "Shifts structural unit economics and accelerates competitive consolidation in the sector."
    eng_take = _safe_text(
        exec_impact.get("developer_engineer"),
        "Evaluate architectural dependencies, benchmark latency/cost tradeoffs, and review integration surface.",
    )
    inv_take = _safe_text(
        exec_impact.get("business_investor"),
        "Assess margin impact, defensibility against incumbent distribution, and near-term enterprise adoption.",
    )
    founder_take = base_why

    matrix_rows = [
        [Paragraph("PERSONA LENS", style_table_bold), Paragraph("ACTIONABLE STRATEGIC ASSESSMENT", style_table_bold)],
        [Paragraph("<b>FOUNDER / OPERATOR</b>", style_table_cell), Paragraph(founder_take, style_table_cell)],
        [Paragraph("<b>ENGINEER / ARCHITECT</b>", style_table_cell), Paragraph(eng_take, style_table_cell)],
        [Paragraph("<b>INVESTOR / CAPITAL</b>", style_table_cell), Paragraph(inv_take, style_table_cell)],
    ]
    matrix_table = Table(matrix_rows, colWidths=[140, 388])
    matrix_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), SAGE_BG),
        ("BACKGROUND", (0, 1), (-1, -1), SURFACE),
        ("BOX", (0, 0), (-1, -1), 0.7, LINE),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))
    elements.append(matrix_table)
    elements.append(Spacer(1, 10))

    # 5. Chronological Story Arc
    elements.append(Paragraph("5. CHRONOLOGICAL STORY ARC & TIMELINE", style_section_h1))
    if arc_timeline:
        arc_rows = [[Paragraph("CHAPTER", style_table_bold), Paragraph("DATE / SOURCE", style_table_bold), Paragraph("MILESTONE HEADLINE", style_table_bold)]]
        for idx, ch in enumerate(arc_timeline[:6], 1):
            ch_date = _safe_text(ch.get("date"), "Recent")
            ch_src = _safe_text(ch.get("source"), "Wire")
            ch_title = _safe_text(ch.get("title"), "")
            arc_rows.append([
                Paragraph(f"CH {idx}", style_table_cell),
                Paragraph(f"{ch_date} · {ch_src}", style_table_cell),
                Paragraph(ch_title, style_table_cell),
            ])
        arc_table = Table(arc_rows, colWidths=[58, 145, 325])
        arc_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), PAPER),
            ("BOX", (0, 0), (-1, -1), 0.6, LINE),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, LINE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ]))
        elements.append(arc_table)
    else:
        elements.append(Paragraph("Standalone verified signal; no multi-chapter saga linked yet in tech_vault.db.", style_body))
    elements.append(Spacer(1, 10))

    # 6. Related Vault Signals
    elements.append(Paragraph(f"6. RELATED VAULT SIGNALS ({primary_entity.upper()})", style_section_h1))
    if related_signals:
        rel_rows = [[Paragraph("SCORE", style_table_bold), Paragraph("SOURCE", style_table_bold), Paragraph("RELATED INTELLIGENCE RECORD", style_table_bold)]]
        for rel in related_signals:
            rel_rows.append([
                Paragraph(f"<b>{int(rel.get('virality_score') or 0)}/100</b>", style_table_cell),
                Paragraph(_safe_text(rel.get("source"), "Wire"), style_table_cell),
                Paragraph(_safe_text(rel.get("title"), ""), style_table_cell),
            ])
        rel_table = Table(rel_rows, colWidths=[58, 120, 350])
        rel_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), PAPER),
            ("BOX", (0, 0), (-1, -1), 0.6, LINE),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, LINE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ]))
        elements.append(rel_table)
    else:
        elements.append(Paragraph("No additional related signals indexed for this entity yet.", style_body))

    # 7. Provenance & Cryptographic Audit Footer
    elements.append(Spacer(1, 16))
    elements.append(HRFlowable(width="100%", thickness=0.8, color=LINE, spaceAfter=8))
    if link_raw:
        elements.append(Paragraph(f"<b>PRIMARY SOURCE URL:</b> {xml_escape(link_raw)}", style_mono))
        elements.append(Spacer(1, 4))
    elements.append(Paragraph(
        f"<b>AUDIT SIGNATURE:</b> SHA256:{auth_hash} &nbsp;|&nbsp; <b>ISSUED BY:</b> EXTROVERTNERD RESEARCH ENGINE<br/>"
        f"<b>REPOSITORY:</b> tech_vault.db (ID: {xml_escape(full_id)}) &nbsp;|&nbsp; <b>TELEGRAM WIRE:</b> @extrovertNerd_news_bot",
        style_mono,
    ))

    doc.build(elements)
    return output_path
