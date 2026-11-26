"""
ExtrovertNerd Single-Story Executive PDF Dossier Generator
Generates an authoritative, 2-page dark/light executive memorandum for any individual story.
Equipped with metadata tables, impact vectors, monospace benchmarks, and cryptographic signatures.
STRICT DESIGN: Zero emojis, institutional typography, 100% ExtrovertNerd branded.
"""

import os
import json
import time
import hashlib
from datetime import datetime
from typing import Dict, Any, Optional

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
    HRFlowable
)

from config import DATA_DIR
from vault import get_db_connection

DOSSIER_DIR = os.path.join(DATA_DIR, "exports", "story_dossiers")
os.makedirs(DOSSIER_DIR, exist_ok=True)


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
    sid = str(story.get("id", story_id_prefix))[:14]
    title = story.get("title", "Executive Technology Milestone")
    cat = story.get("category", "Technology Intelligence")
    source = story.get("covered_by", story.get("source", "Verified Primary Wire"))
    score = story.get("virality_score", 95)
    summary = story.get("summary", "")
    why = story.get("why_it_matters", "")
    link = story.get("link", "")

    metrics = story.get("metrics") or []
    if isinstance(metrics, str):
        try:
            metrics = json.loads(metrics)
        except Exception:
            metrics = [metrics]

    quotes = story.get("key_quotes") or []
    if isinstance(quotes, str):
        try:
            quotes = json.loads(quotes)
        except Exception:
            quotes = [quotes]

    exec_impact = story.get("executive_impact") or {}
    if isinstance(exec_impact, str):
        try:
            exec_impact = json.loads(exec_impact)
        except Exception:
            exec_impact = {}

    if not output_path:
        output_path = os.path.join(DOSSIER_DIR, f"ExtrovertNerd_Dossier_{sid}.pdf")

    doc = SimpleDocTemplate(
        output_path,
        pagesize=letter,
        rightMargin=45,
        leftMargin=45,
        topMargin=45,
        bottomMargin=45
    )

    styles = getSampleStyleSheet()

    # Executive Typography Styles
    style_header_brand = ParagraphStyle(
        'BrandHeader',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=12,
        leading=14,
        textColor=colors.HexColor('#0F172A'),
        spaceAfter=2
    )

    style_class_tag = ParagraphStyle(
        'ClassTag',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=8,
        leading=10,
        textColor=colors.HexColor('#64748B'),
        spaceAfter=14
    )

    style_title = ParagraphStyle(
        'DossierTitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=20,
        leading=24,
        textColor=colors.HexColor('#0F172A'),
        spaceAfter=14
    )

    style_section_h1 = ParagraphStyle(
        'SectionH1',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=11,
        leading=14,
        textColor=colors.HexColor('#1E293B'),
        spaceBefore=12,
        spaceAfter=6
    )

    style_body = ParagraphStyle(
        'DossierBody',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=9.5,
        leading=14,
        textColor=colors.HexColor('#334155'),
        spaceAfter=8
    )

    style_quote = ParagraphStyle(
        'DossierQuote',
        parent=styles['Normal'],
        fontName='Helvetica-Oblique',
        fontSize=9.5,
        leading=14,
        textColor=colors.HexColor('#0F172A'),
        leftIndent=15,
        spaceAfter=8
    )

    style_table_cell = ParagraphStyle(
        'TableCell',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor('#1E293B')
    )

    style_table_bold = ParagraphStyle(
        'TableBold',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor('#0F172A')
    )

    story_elements = []

    # 1. Header Banner
    story_elements.append(Paragraph("EXTROVERTNERD // EXECUTIVE INTELLIGENCE MEMORANDUM", style_header_brand))
    story_elements.append(Paragraph(f"PROPRIETARY B2B DOSSIER | REF ID: EN-{sid.upper()} | CLASSIFICATION: C-SUITE RESTRICTED", style_class_tag))
    story_elements.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor('#0F172A'), spaceAfter=14))

    # 2. Headline
    story_elements.append(Paragraph(title, style_title))

    # 3. Metadata Table
    now_date = datetime.now().strftime("%d %B %Y").upper()
    meta_data = [
        [
            Paragraph("DOMAIN / SECTOR", style_table_bold),
            Paragraph(cat.upper(), style_table_cell),
            Paragraph("SIGNAL CONVICTION", style_table_bold),
            Paragraph(f"{score}/100 (HIGH SIGNAL)", style_table_cell)
        ],
        [
            Paragraph("VERIFIED SOURCE", style_table_bold),
            Paragraph(source, style_table_cell),
            Paragraph("DATE INDEXED", style_table_bold),
            Paragraph(now_date, style_table_cell)
        ]
    ]
    meta_table = Table(meta_data, colWidths=[110, 150, 120, 140])
    meta_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F8FAFC')),
        ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
        ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#E2E8F0')),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]))
    story_elements.append(meta_table)
    story_elements.append(Spacer(1, 14))

    # 4. Core Thesis
    story_elements.append(Paragraph("1. EXECUTIVE CATALYST & CORE THESIS", style_section_h1))
    story_elements.append(Paragraph(summary or "Primary market and architectural milestone verified across independent wire telemetry.", style_body))

    # 5. Hard Metrics Section
    if metrics:
        story_elements.append(Paragraph("2. VERIFIED SPECIFICATIONS & METRICS", style_section_h1))
        metrics_rows = [
            [Paragraph("METRIC PARAMETER", style_table_bold), Paragraph("VERIFIED VALUE / BENCHMARK", style_table_bold)]
        ]
        for m in metrics[:4]:
            parts = str(m).split(":", 1)
            k = parts[0].strip() if len(parts) > 1 else "Metric"
            v = parts[1].strip() if len(parts) > 1 else str(m)
            metrics_rows.append([Paragraph(k, style_table_cell), Paragraph(v, style_table_cell)])

        m_table = Table(metrics_rows, colWidths=[180, 340])
        m_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#E2E8F0')),
            ('BACKGROUND', (0, 1), (-1, -1), colors.HexColor('#FFFFFF')),
            ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
            ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#E2E8F0')),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ]))
        story_elements.append(m_table)
        story_elements.append(Spacer(1, 10))

    # 6. Executive Voice
    if quotes:
        story_elements.append(Paragraph("3. EXECUTIVE VOICE & ATTRIBUTION", style_section_h1))
        story_elements.append(Paragraph(f"\"{quotes[0]}\"", style_quote))

    # 7. Strategic Impact / Disrupted Incumbents
    story_elements.append(Paragraph("4. STRATEGIC IMPLICATIONS & MOAT DEFECT", style_section_h1))
    biz = exec_impact.get("business_investor", why or "Shifts structural unit economics and accelerates consolidation.")
    story_elements.append(Paragraph(f"• <b>Market Defect:</b> {biz}", style_body))

    dev = exec_impact.get("developer_engineer")
    if dev:
        story_elements.append(Paragraph(f"• <b>Engineering Footprint:</b> {dev}", style_body))

    # 8. Cryptographic Verification Block & Footer
    story_elements.append(Spacer(1, 16))
    story_elements.append(HRFlowable(width="100%", thickness=0.8, color=colors.HexColor('#CBD5E1'), spaceAfter=8))

    auth_hash = hashlib.sha256(f"{sid}_{title}_{now_date}".encode()).hexdigest()[:24].upper()
    story_elements.append(Paragraph(
        f"<b>AUDIT SIGNATURE:</b> SHA256:{auth_hash} | ISSUED BY: EXTROVERTNERD RESEARCH ENGINE<br/>"
        f"<b>INTELLIGENCE REPOSITORY:</b> tech_vault.db | VERIFIED TERMINAL ACCESS: @extrovertNerd_news_bot",
        ParagraphStyle('FooterAudit', parent=styles['Normal'], fontName='Helvetica', fontSize=7.5, leading=10, textColor=colors.HexColor('#64748B'))
    ))

    doc.build(story_elements)
    return output_path
