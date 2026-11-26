import os
from datetime import datetime
from typing import List, Dict, Any
from PIL import Image, ImageDraw, ImageFont

CARD_SIZE = (1080, 1350)

# Professional Executive Palette (Deep Slate & Cyan Accent)
COLOR_BG            = (15, 23, 42)      # Slate 900
COLOR_CARD_BG       = (30, 41, 59)      # Slate 800
COLOR_ACCENT        = (56, 189, 248)    # Sky 400 (Electric Cyan)
COLOR_ACCENT_BG     = (12, 74, 110)     # Sky 900
COLOR_TEXT_PRIMARY  = (255, 255, 255)   # Crisp White
COLOR_TEXT_MUTED    = (148, 163, 184)   # Slate 400
COLOR_TEXT_BODY     = (226, 232, 240)   # Slate 200
COLOR_BORDER        = (51, 65, 85)      # Slate 700


def get_font(size: int, bold: bool = False):
    candidates = [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/System/Library/Fonts/HelveticaBold.ttc" if bold else "/System/Library/Fonts/Helvetica.ttc",
        "/Library/Fonts/Arial Bold.ttf" if bold else "/Library/Fonts/Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size=size, index=0)
            except Exception:
                try:
                    return ImageFont.truetype(p, size=size)
                except Exception:
                    continue
    return ImageFont.load_default()


def wrap_text(text: str, font, max_width: int, draw: ImageDraw.ImageDraw) -> List[str]:
    words = text.split()
    if not words:
        return []
    lines = []
    curr = []
    for w in words:
        test_line = " ".join(curr + [w])
        if draw.textlength(test_line, font=font) <= max_width:
            curr.append(w)
        else:
            if curr:
                lines.append(" ".join(curr))
            curr = [w]
    if curr:
        lines.append(" ".join(curr))
    return lines


def render_cover_slide(date_str: str, top_stories: List[Dict[str, Any]], output_path: str):
    """Renders an authoritative, executive-ready cover slide for LinkedIn."""
    img = Image.new("RGB", CARD_SIZE, COLOR_BG)
    draw = ImageDraw.Draw(img)

    # Decorative top accent stripe
    draw.rectangle([(0, 0), (1080, 16)], fill=COLOR_ACCENT)

    # Top Tag / Header Pill
    font_pill = get_font(24, bold=True)
    draw.rounded_rectangle([(70, 70), (450, 120)], radius=8, fill=COLOR_ACCENT_BG)
    draw.text((90, 82), "EXECUTIVE TECH RADAR", font=font_pill, fill=COLOR_ACCENT)

    # Date
    font_date = get_font(26, bold=False)
    draw.text((70, 150), f"EDITION: {date_str.upper()}", font=font_date, fill=COLOR_TEXT_MUTED)

    # Big Headline
    font_title = get_font(68, bold=True)
    title_text = "The 5 Strategic Tech & AI Shifts"
    lines = wrap_text(title_text, font_title, 940, draw)
    y = 220
    for line in lines:
        draw.text((70, y), line, font=font_title, fill=COLOR_TEXT_PRIMARY)
        y += 82

    # Subtitle
    font_sub = get_font(32, bold=False)
    sub_text = "A curated executive briefing on model breakthroughs, silicon moves, and enterprise velocity."
    sub_lines = wrap_text(sub_text, font_sub, 940, draw)
    y += 10
    for line in sub_lines:
        draw.text((70, y), line, font=font_sub, fill=COLOR_TEXT_MUTED)
        y += 44

    # Preview Agenda Card
    y += 40
    draw.rounded_rectangle([(70, y), (1010, y + 480)], radius=16, fill=COLOR_CARD_BG, outline=COLOR_BORDER, width=2)

    font_agenda_title = get_font(28, bold=True)
    draw.text((105, y + 30), "IN THIS BRIEFING:", font=font_agenda_title, fill=COLOR_ACCENT)

    font_item = get_font(26, bold=False)
    font_num = get_font(26, bold=True)
    item_y = y + 80
    for idx, s in enumerate(top_stories[:5], start=1):
        draw.text((105, item_y), f"0{idx}", font=font_num, fill=COLOR_ACCENT)
        title_summary = s.get("title", "")
        if len(title_summary) > 60:
            title_summary = title_summary[:57] + "..."
        draw.text((165, item_y), title_summary, font=font_item, fill=COLOR_TEXT_BODY)
        item_y += 75

    # Bottom Swipe Prompt
    bottom_y = 1200
    font_bottom = get_font(30, bold=True)
    draw.text((70, bottom_y), "Swipe through for key takeaways & impact ->", font=font_bottom, fill=COLOR_ACCENT)

    img.save(output_path, "JPEG", quality=95)


def render_content_slide(story: Dict[str, Any], index: int, total: int, output_path: str):
    """
    Renders an editorial, impact-driven LinkedIn slide with:
    1. The Event (What happened)
    2. The Signal (Verified source & metrics)
    3. Strategic Impact (Why leaders and developers should care)
    """
    img = Image.new("RGB", CARD_SIZE, COLOR_BG)
    draw = ImageDraw.Draw(img)

    # Top accent line
    draw.rectangle([(0, 0), (1080, 14)], fill=COLOR_ACCENT)

    # Top metadata row: Index and Category
    font_meta = get_font(24, bold=True)
    draw.text((70, 60), f"SHIFT {index:02d} / {total:02d}", font=font_meta, fill=COLOR_ACCENT)

    cat = story.get("category", "TECH INTELLIGENCE").upper()
    cat_width = draw.textlength(cat, font=font_meta)
    draw.rounded_rectangle([(1010 - cat_width - 30, 52), (1010, 92)], radius=6, fill=COLOR_CARD_BG)
    draw.text((1010 - cat_width - 15, 60), cat, font=font_meta, fill=COLOR_TEXT_MUTED)

    # Big Headline
    font_headline = get_font(52, bold=True)
    title = story.get("title", "")
    lines = wrap_text(title, font_headline, 940, draw)
    y = 125
    for line in lines[:3]:
        draw.text((70, y), line, font=font_headline, fill=COLOR_TEXT_PRIMARY)
        y += 66

    # Section 1: The Development (Card)
    y += 25
    card_1_y = y
    draw.rounded_rectangle([(70, card_1_y), (1010, card_1_y + 260)], radius=12, fill=COLOR_CARD_BG, outline=COLOR_BORDER, width=2)
    
    font_section_label = get_font(22, bold=True)
    draw.text((100, card_1_y + 25), "[THE DEVELOPMENT]", font=font_section_label, fill=COLOR_ACCENT)

    font_body = get_font(30, bold=False)
    summary = story.get("summary", "") or "Critical technological milestone reported by global industry sources."
    summary_lines = wrap_text(summary, font_body, 850, draw)
    body_y = card_1_y + 65
    for line in summary_lines[:4]:
        draw.text((100, body_y), line, font=font_body, fill=COLOR_TEXT_BODY)
        body_y += 42

    # Section 2: Strategic Impact (Why It Matters)
    y = card_1_y + 290
    card_2_y = y
    draw.rounded_rectangle([(70, card_2_y), (1010, card_2_y + 320)], radius=12, fill=COLOR_ACCENT_BG, outline=COLOR_ACCENT, width=2)

    draw.text((100, card_2_y + 25), "[STRATEGIC IMPACT]", font=font_section_label, fill=COLOR_ACCENT)

    why_text = story.get("why_it_matters", "") or "Directly impacts roadmap decisions, infrastructure cost models, and tech adoption."
    why_lines = wrap_text(why_text, font_body, 850, draw)
    why_y = card_2_y + 70
    for line in why_lines[:5]:
        draw.text((100, why_y), line, font=font_body, fill=COLOR_TEXT_PRIMARY)
        why_y += 44

    # Section 3: Hard Quantitative Metrics & Stats (if extracted)
    metrics = story.get("metrics") or []
    if metrics:
        metric_y = card_2_y + 345
        draw.rounded_rectangle([(70, metric_y), (1010, min(1180, metric_y + 110))], radius=10, fill=COLOR_CARD_BG, outline=COLOR_BORDER, width=1)
        font_metric_label = get_font(20, bold=True)
        draw.text((100, metric_y + 16), "[QUANTITATIVE METRICS & SPECS]", font=font_metric_label, fill=COLOR_ACCENT)
        font_metric_val = get_font(26, bold=True)
        metric_str = "   •   ".join(metrics[:4])
        draw.text((100, metric_y + 55), metric_str, font=font_metric_val, fill=COLOR_TEXT_PRIMARY)

    # Bottom Source Tag
    source = story.get("source", "Verified Industry Wire")
    font_source = get_font(24, bold=False)
    draw.text((70, 1220), f"Verified Source: {source}", font=font_source, fill=COLOR_TEXT_MUTED)

    img.save(output_path, "JPEG", quality=95)


def render_closing_slide(date_str: str, output_path: str):
    """Renders a high-converting discussion and takeaway slide."""
    img = Image.new("RGB", CARD_SIZE, COLOR_BG)
    draw = ImageDraw.Draw(img)

    draw.rectangle([(0, 0), (1080, 16)], fill=COLOR_ACCENT)

    font_title = get_font(58, bold=True)
    draw.text((70, 180), "Strategic Takeaways", font=font_title, fill=COLOR_TEXT_PRIMARY)

    font_sub = get_font(32, bold=False)
    sub_lines = wrap_text(
        "Technology cycles are accelerating. Staying ahead requires tracking structural shifts—not just surface noise.",
        font_sub, 940, draw
    )
    y = 270
    for line in sub_lines:
        draw.text((70, y), line, font=font_sub, fill=COLOR_TEXT_MUTED)
        y += 46

    # Action Card
    y += 50
    draw.rounded_rectangle([(70, y), (1010, y + 420)], radius=16, fill=COLOR_CARD_BG, outline=COLOR_BORDER, width=2)

    font_q = get_font(34, bold=True)
    draw.text((105, y + 50), "Question for Tech Leaders & Devs:", font=font_q, fill=COLOR_ACCENT)

    font_q_text = get_font(36, bold=False)
    q_lines = wrap_text(
        "Which of these developments directly influences your 2026 technical strategy or team priorities?",
        font_q_text, 800, draw
    )
    qy = y + 115
    for line in q_lines:
        draw.text((105, qy), line, font=font_q_text, fill=COLOR_TEXT_PRIMARY)
        qy += 52

    font_cta = get_font(30, bold=True)
    draw.text((105, y + 330), "Drop your perspective in the comments below.", font=font_cta, fill=COLOR_ACCENT)

    # Footer
    font_footer = get_font(26, bold=False)
    draw.text((70, 1220), f"Executive Tech Intelligence | Edition {date_str}", font=font_footer, fill=COLOR_TEXT_MUTED)

    img.save(output_path, "JPEG", quality=95)


def build_linkedin_story_post(story: Dict[str, Any]) -> str:
    """Formats an executive standalone post for a single breaking tech event."""
    title = story.get("title", "")
    summary = story.get("summary", "")
    why = story.get("why_it_matters", "")
    cat = (story.get("category") or "Tech Intelligence").upper()
    source = story.get("source", "Verified Wire")
    metrics = story.get("metrics") or []
    if isinstance(metrics, str):
        metrics = [metrics]
    quotes = story.get("key_quotes") or []
    if isinstance(quotes, str):
        quotes = [quotes]

    copy = (
        f"[EXECUTIVE BRIEFING: {title.upper()}]\n\n"
        f"Domain: {cat} | Verified Source: {source}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"THE DEVELOPMENT:\n{summary}\n\n"
    )
    if metrics:
        copy += f"QUANTITATIVE METRICS:\n• {' • '.join(metrics[:4])}\n\n"
    if quotes:
        copy += f"EXECUTIVE VOICE:\n\"{quotes[0]}\"\n\n"
    if why:
        copy += f"STRATEGIC IMPLICATIONS:\n{why}\n\n"

    copy += (
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"For real-time research dossiers and context interrogation:\n"
        f"https://t.me/extrovertNerd_news_bot\n\n"
        f"#TechLeadership #Engineering #EnterpriseTech #CTO #ExtrovertNerd"
    )
    return copy


def build_linkedin_executive_deck(top_stories: List[Dict[str, Any]], date_str: str, output_folder: str) -> str:
    """
    Renders an isolated, dedicated LinkedIn Executive Deck (PDF).
    1 Cover + 5 Shift Cards + 1 Closing Discussion Card = 7 high-impact pages.
    """
    os.makedirs(output_folder, exist_ok=True)
    slides_temp_dir = os.path.join(output_folder, "deck_slides")
    os.makedirs(slides_temp_dir, exist_ok=True)

    slide_images = []

    # 1. Cover
    cover_path = os.path.join(slides_temp_dir, "slide_01_cover.jpg")
    render_cover_slide(date_str, top_stories, cover_path)
    slide_images.append(Image.open(cover_path).convert("RGB"))

    # 2. Content Slides (Top 5 Strategic Shifts)
    selected_5 = top_stories[:5]
    for idx, story in enumerate(selected_5, start=1):
        s_path = os.path.join(slides_temp_dir, f"slide_{idx+1:02d}_shift.jpg")
        render_content_slide(story, index=idx, total=len(selected_5), output_path=s_path)
        slide_images.append(Image.open(s_path).convert("RGB"))

    # 3. Closing Slide
    close_path = os.path.join(slides_temp_dir, f"slide_{len(selected_5)+2:02d}_closing.jpg")
    render_closing_slide(date_str, close_path)
    slide_images.append(Image.open(close_path).convert("RGB"))

    # Compile into PDF
    pdf_filename = f"LinkedIn_Executive_Deck_{datetime.now().strftime('%Y%m%d')}.pdf"
    pdf_path = os.path.join(output_folder, pdf_filename)

    if slide_images:
        slide_images[0].save(
            pdf_path,
            "PDF",
            resolution=100.0,
            save_all=True,
            append_images=slide_images[1:]
        )

    # Generate isolated LinkedIn post copy
    copy_path = os.path.join(output_folder, "linkedin_post.txt")
    copy_text = (
        f"[EXECUTIVE TECH RADAR — {date_str.upper()}]\n\n"
        f"Technology cycles are accelerating. Staying ahead requires tracking structural shifts—not just surface noise.\n\n"
        f"Here are the 5 strategic developments reshaping the tech and AI landscape today:\n\n"
    )
    for idx, s in enumerate(selected_5, start=1):
        arc_badge = f" [Story Arc: Chapter {s.get('arc_chapter', len(s.get('arc_timeline', [])))}]" if s.get("arc_timeline") else ""
        copy_text += f"{idx}. {s.get('title')}{arc_badge}\n"
        if s.get("metrics"):
            copy_text += f"   Key Metrics: {', '.join(s['metrics'])}\n"
        if s.get("key_quotes"):
            copy_text += f"   Executive Quote: \"{s['key_quotes'][0]}\"\n"
        if s.get("why_it_matters"):
            copy_text += f"   Strategic Impact: {s.get('why_it_matters')}\n"
        if s.get("arc_timeline") and len(s["arc_timeline"]) > 1:
            copy_text += f"   Chronological Arc:\n"
            for ch in s["arc_timeline"]:
                copy_text += f"   • {ch['date']}: {ch['title'][:55]}...\n"
        copy_text += "\n"

    copy_text += (
        f"\n[Swipe through the 7-page visual executive deck attached below for full takeaways]\n\n"
        f"Which of these moves will affect your roadmap the most? Let's discuss in the comments.\n\n"
        f"#TechLeadership #ArtificialIntelligence #Engineering #Innovation #CTO #SoftwareArchitecture"
    )

    with open(copy_path, "w", encoding="utf-8") as f:
        f.write(copy_text)

    print(f"[OK] Isolated LinkedIn Executive Deck created: {pdf_path}")
    print(f"[OK] Isolated LinkedIn Post Copy created: {copy_path}")
    return pdf_path
