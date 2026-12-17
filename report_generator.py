import os
import html as html_lib
import json
from datetime import datetime, timedelta
from typing import List, Dict, Any
from xml.sax.saxutils import escape as xml_escape


def _xml_safe(val: Any) -> str:
    return xml_escape(html_lib.unescape(str(val or "")))
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, HRFlowable
from vault import get_db_connection, get_vault_stats, get_categorized_digest, list_recent_arcs
from velocity import compute_trend_velocity, get_pre_viral_alerts
from config import DATA_DIR, PAGE_HANDLE

REPORT_DIR = os.path.join(DATA_DIR, "exports", "b2b_reports")
os.makedirs(REPORT_DIR, exist_ok=True)


def generate_b2b_executive_report(output_filename: str = None) -> str:
    """
    Generates an authoritative, multi-page B2B Executive Intelligence Dossier (PDF).
    Designed for CTOs, founders, engineering leaders, and investors.
    """
    date_str = datetime.now().strftime("%d %B %Y").upper()
    date_code = datetime.now().strftime("%Y%m%d")

    if not output_filename:
        output_filename = f"Executive_Tech_Dossier_{date_code}.pdf"

    pdf_path = os.path.join(REPORT_DIR, output_filename)
    doc = SimpleDocTemplate(
        pdf_path,
        pagesize=letter,
        rightMargin=45,
        leftMargin=45,
        topMargin=45,
        bottomMargin=45
    )

    styles = getSampleStyleSheet()

    # Custom Executive Styles
    style_cover_title = ParagraphStyle(
        'CoverTitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=26,
        leading=32,
        textColor=colors.HexColor('#0F172A'),
        spaceAfter=12
    )

    style_cover_sub = ParagraphStyle(
        'CoverSub',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=12,
        leading=18,
        textColor=colors.HexColor('#475569'),
        spaceAfter=25
    )

    style_h1 = ParagraphStyle(
        'SecHeading',
        parent=styles['Heading1'],
        fontName='Helvetica-Bold',
        fontSize=16,
        leading=22,
        textColor=colors.HexColor('#0284C7'),
        spaceBefore=14,
        spaceAfter=8
    )

    style_h2 = ParagraphStyle(
        'StoryTitle',
        parent=styles['Heading2'],
        fontName='Helvetica-Bold',
        fontSize=12,
        leading=16,
        textColor=colors.HexColor('#1E293B'),
        spaceBefore=8,
        spaceAfter=4
    )

    style_body = ParagraphStyle(
        'BodyDark',
        parent=styles['BodyText'],
        fontName='Helvetica',
        fontSize=9.5,
        leading=14,
        textColor=colors.HexColor('#334155'),
        spaceAfter=4
    )

    style_impact = ParagraphStyle(
        'ImpactBox',
        parent=styles['BodyText'],
        fontName='Helvetica-Bold',
        fontSize=9,
        leading=13,
        textColor=colors.HexColor('#0369A1'),
        spaceBefore=2,
        spaceAfter=6
    )

    story_elements = []

    # 1. Header / Cover Block
    story_elements.append(Paragraph(f"<b>EXTROVERTNERD INTELLIGENCE GROUP</b> | EXECUTIVE DOSSIER", style_cover_sub))
    story_elements.append(Paragraph(f"GLOBAL TECH & AI RADAR REPORT", style_cover_title))
    story_elements.append(Paragraph(f"<b>Edition:</b> {date_str} &nbsp;|&nbsp; <b>Publisher:</b> {PAGE_HANDLE} &nbsp;|&nbsp; <b>Distribution:</b> Proprietary & Confidential", style_cover_sub))
    story_elements.append(HRFlowable(width="100%", thickness=2, color=colors.HexColor('#0284C7'), spaceAfter=15))

    # Executive Overview
    stats = get_vault_stats()
    overview_text = (
        f"This briefing synthesizes intelligence harvested across 30+ tier-1 engineering feeds, "
        f"Hacker News, Hugging Face research papers, and arXiv AI preprints. "
        f"Currently indexing <b>{stats['total_stories']} verified technology milestones</b> across "
        f"foundation models, cybersecurity, infrastructure, and deeptech."
    )
    story_elements.append(Paragraph(overview_text, style_body))
    story_elements.append(Spacer(1, 15))

    # 2. Pre-Viral Velocity Radar Table
    story_elements.append(Paragraph("1. PRE-VIRAL MOMENTUM RADAR (ACCELERATING TOPICS)", style_h1))
    story_elements.append(Paragraph("Topics exhibiting exponential mention acceleration across developer and research channels before mainstream media saturation:", style_body))
    story_elements.append(Spacer(1, 8))

    trends = compute_trend_velocity(hours_recent=48)[:6]
    table_data = [["KEYWORD / TOPIC", "STATUS", "ACCELERATION", "DOMAIN / VERTICAL"]]
    for t in trends:
        table_data.append([
            t['keyword'],
            t['status'],
            f"{t['velocity_ratio']}x velocity",
            ", ".join(t['categories'])
        ])

    trend_table = Table(table_data, colWidths=[150, 110, 110, 150])
    trend_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#0F172A')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.HexColor('#F8FAFC')),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 9),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CBD5E1')),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.HexColor('#F8FAFC'), colors.HexColor('#FFFFFF')])
    ]))
    story_elements.append(trend_table)
    story_elements.append(Spacer(1, 15))

    # 2.5 Active Developing Story Arcs (Timelines)
    active_arcs = list_recent_arcs(limit=3)
    if active_arcs:
        story_elements.append(Paragraph("2. ACTIVE DEVELOPING STORY ARCS (CHRONOLOGICAL TIMELINES)", style_h1))
        story_elements.append(Paragraph("Chronological tracking of evolving multi-day technology narratives and executive sagas:", style_body))
        story_elements.append(Spacer(1, 6))

        for arc in active_arcs:
            arc_name = arc.get('arc_title') or arc.get('name') or 'Developing Story Arc'
            story_elements.append(Paragraph(f"<b>⏳ {_xml_safe(arc_name.upper())}</b>", style_h2))
            if arc.get("summary_arc"):
                story_elements.append(Paragraph(f"{_xml_safe(arc['summary_arc'])}", style_body))

            timeline = arc.get("timeline", [])
            if timeline and isinstance(timeline, list):
                for ch in timeline[-4:]:  # Show up to 4 most recent milestones
                    if isinstance(ch, dict):
                        ch_date = _xml_safe(ch.get('date', 'Recent'))
                        ch_source = _xml_safe(ch.get('source', 'Wire'))
                        ch_title = _xml_safe(ch.get('title', 'Milestone'))
                        story_elements.append(Paragraph(f"&nbsp;&nbsp;&nbsp;• <b>{ch_date}</b> [{ch_source}]: {ch_title}", style_body))
            story_elements.append(Spacer(1, 8))
        story_elements.append(Spacer(1, 10))

    # 3. Top Strategic Breakthroughs & Impact
    story_elements.append(Paragraph("3. STRATEGIC BREAKTHROUGHS & EXECUTIVE TAKEAWAYS", style_h1))
    
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT title, summary, why_it_matters, source, link, virality_score, metrics, key_quotes
        FROM stories
        ORDER BY virality_score DESC, harvested_at DESC
        LIMIT 5
    """)
    top_items = cursor.fetchall()
    conn.close()

    for idx, item in enumerate(top_items, start=1):
        story_elements.append(Paragraph(f"<b>0{idx}. {_xml_safe(item['title'])}</b> &nbsp;[Score: {int(item['virality_score'] or 0)}/100 | {_xml_safe(item['source'])}]", style_h2))
        story_elements.append(Paragraph(f"{_xml_safe(item['summary'])}", style_body))
        
        # Parse metrics if present
        if item['metrics']:
            try:
                m_list = json.loads(item['metrics']) if isinstance(item['metrics'], str) else item['metrics']
                if m_list:
                    story_elements.append(Paragraph(f"<b>[HARD METRICS]</b> {', '.join(_xml_safe(m) for m in m_list)}", style_impact))
            except Exception:
                pass

        if item['why_it_matters']:
            story_elements.append(Paragraph(f"<b>[STRATEGIC IMPACT]</b> {_xml_safe(item['why_it_matters'])}", style_impact))
        src_url = str(item['link'] or "").strip()
        if src_url.lower().startswith(("http://", "https://")):
            story_elements.append(Paragraph(f"<b>[SOURCE URL]</b> {_xml_safe(src_url)}", style_body))
        story_elements.append(Spacer(1, 6))

    story_elements.append(Spacer(1, 10))

    # 4. Domain Radar (Categorized Quick Hits)
    story_elements.append(Paragraph("3. CROSS-DOMAIN INTELLIGENCE RADAR", style_h1))
    digest = get_categorized_digest(hours=48, per_category_limit=3)

    for cat, items in digest.items():
        if not items:
            continue
        story_elements.append(Paragraph(f"<b>[CATEGORY: {_xml_safe(cat.upper())}]</b>", style_h2))
        for itm in items[:2]:
            story_elements.append(Paragraph(f"• <b>{_xml_safe(itm['title'])}</b> — {_xml_safe(itm['summary'])} <i>({_xml_safe(itm['source'])})</i>", style_body))
        story_elements.append(Spacer(1, 4))

    # Footer note
    story_elements.append(Spacer(1, 20))
    story_elements.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor('#E2E8F0'), spaceAfter=10))
    story_elements.append(Paragraph(f"<i>Prepared autonomously by ExtrovertNerd Intelligence Engine. Confidential B2B subscriber dossier. Contact: {PAGE_HANDLE}</i>", style_body))

    doc.build(story_elements)
    print(f"[OK] B2B Executive Intelligence Dossier generated: {pdf_path}")
    return pdf_path


# Aliases for convenience
generate_daily_report = generate_b2b_executive_report


if __name__ == "__main__":
    generate_b2b_executive_report()
