"""
ExtrovertNerd Dark-Mode Visual Social Card Generator
Generates high-aesthetic 1200x675 executive intelligence cards for Telegram photo previews,
social share links, and PDF attachments using Pillow (PIL).
"""

import os
import re
import json
import textwrap
from typing import Dict, Any, List, Optional
from PIL import Image, ImageDraw, ImageFont

CARDS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "static", "cards")
os.makedirs(CARDS_DIR, exist_ok=True)

# System Font Search Path
FONT_CANDIDATES = [
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Menlo.ttc",
]


def get_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    """Safely loads a crisp system font at the requested size with default fallback."""
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            try:
                # Index 1 in Helvetica.ttc is often bold
                index = 1 if bold and path.endswith(".ttc") else 0
                return ImageFont.truetype(path, size=size, index=index)
            except Exception:
                try:
                    return ImageFont.truetype(path, size=size)
                except Exception:
                    continue
    return ImageFont.load_default()


def clean_text(text: str) -> str:
    """Strips HTML tags and extra whitespace."""
    if not text:
        return ""
    clean = re.sub(r"<[^>]+>", " ", text)
    clean = re.sub(r"\s+", " ", clean).strip()
    return clean


def generate_briefing_card(story: Dict[str, Any], output_path: Optional[str] = None) -> str:
    """
    Renders a dark-mode 1200x675 high-impact visual intelligence card for the briefing.
    Returns the absolute path to the generated image.
    """
    width, height = 1200, 675

    # 1. Base Canvas - Deep Obsidian to Slate Gradient
    img = Image.new("RGB", (width, height), color="#070b14")
    draw = ImageDraw.Draw(img)

    # Gradient background
    for y in range(height):
        ratio = y / height
        # Interpolate between #070b14 and #111827
        r = int(7 * (1 - ratio) + 17 * ratio)
        g = int(11 * (1 - ratio) + 24 * ratio)
        b = int(20 * (1 - ratio) + 39 * ratio)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    # Subtle tech grid lines
    grid_color = (255, 255, 255, 12)
    for x in range(0, width, 60):
        draw.line([(x, 0), (x, height)], fill=(20, 27, 45), width=1)
    for y in range(0, height, 60):
        draw.line([(0, y), (width, y)], fill=(20, 27, 45), width=1)

    # Accent decorative top bar
    draw.rectangle([0, 0, width, 6], fill="#38bdf8")

    # 2. Typography Setup
    font_brand = get_font(20, bold=True)
    font_badge = get_font(18, bold=True)
    font_title = get_font(38, bold=True)
    font_body = get_font(22, bold=False)
    font_pill = get_font(18, bold=True)
    font_footer = get_font(16, bold=False)

    # 3. Header Row
    margin_x = 70
    curr_y = 45

    # Left: Brand Tag
    # Draw cyan dot
    draw.ellipse([margin_x, curr_y + 4, margin_x + 12, curr_y + 16], fill="#38bdf8")
    draw.text((margin_x + 22, curr_y), "EXTROVERTNERD // TECH INTELLIGENCE", fill="#38bdf8", font=font_brand)

    # Right: Category Badge & Signal Badge
    cat = clean_text(story.get("category", "TECH INTEL")).upper()
    score = story.get("virality_score", 95)

    badge_text = f"SIGNAL: {score}/100"
    badge_color = "#10b981" if score >= 80 else "#f59e0b"

    # Draw badges
    draw.text((width - margin_x - 170, curr_y), badge_text, fill=badge_color, font=font_badge)

    # 4. Category Pill
    curr_y += 50
    cat_pill_text = f"[{cat}]"
    draw.text((margin_x, curr_y), cat_pill_text, fill="#94a3b8", font=font_badge)

    # 5. Main Title (Word Wrapped)
    curr_y += 38
    raw_title = clean_text(story.get("title", "Breaking Technology Breakthrough"))
    title_lines = textwrap.wrap(raw_title, width=44)[:3]

    for line in title_lines:
        draw.text((margin_x, curr_y), line, fill="#ffffff", font=font_title)
        curr_y += 48

    # 6. Accent Divider Line
    curr_y += 15
    draw.line([(margin_x, curr_y), (width - margin_x, curr_y)], fill="#334155", width=2)
    # Bright cyan accent segment
    draw.line([(margin_x, curr_y), (margin_x + 140, curr_y)], fill="#38bdf8", width=3)
    curr_y += 25

    # 7. Takeaways (30-Sec Briefing)
    summary = clean_text(story.get("summary", ""))
    key_devs = story.get("key_developments", [])
    if isinstance(key_devs, str):
        try:
            key_devs = json.loads(key_devs)
        except Exception:
            key_devs = []

    bullet_points = []
    if key_devs and isinstance(key_devs, list):
        bullet_points = [clean_text(str(d)) for d in key_devs[:2]]
    elif summary:
        bullet_points = textwrap.wrap(summary, width=80)[:2]

    for bp in bullet_points:
        # Draw bullet indicator
        draw.ellipse([margin_x + 2, curr_y + 8, margin_x + 10, curr_y + 16], fill="#38bdf8")
        wrapped_bp = textwrap.wrap(bp, width=80)[:1]
        if wrapped_bp:
            draw.text((margin_x + 24, curr_y), wrapped_bp[0], fill="#cbd5e1", font=font_body)
            curr_y += 34

    # 8. Metric Badges Row
    metrics = story.get("metrics")
    if isinstance(metrics, str):
        try:
            metrics = json.loads(metrics)
        except Exception:
            metrics = [metrics]
    if not metrics:
        metrics = [f"Signal {score}/100", "Verified Wire", "Real-Time"]

    curr_y = max(curr_y + 15, 520)
    pill_x = margin_x

    for m in [clean_text(str(x)) for x in metrics[:3]]:
        m_str = f"  {m}  "
        # Bounding box calculation
        bbox = font_pill.getbbox(m_str) if hasattr(font_pill, "getbbox") else (0, 0, len(m_str) * 11, 24)
        pill_w = (bbox[2] - bbox[0]) + 16
        pill_h = 32

        if pill_x + pill_w > width - margin_x:
            break

        # Rounded rectangle pill
        draw.rounded_rectangle(
            [pill_x, curr_y, pill_x + pill_w, curr_y + pill_h],
            radius=6,
            fill="#1e293b",
            outline="#475569",
            width=1
        )
        draw.text((pill_x + 8, curr_y + 5), m, fill="#38bdf8", font=font_pill)
        pill_x += pill_w + 14

    # 9. Bottom Footer Bar
    footer_y = 615
    draw.line([(margin_x, footer_y - 12), (width - margin_x, footer_y - 12)], fill="#1e293b", width=1)

    source = clean_text(story.get("source", "Autonomous Intelligence Vault"))
    draw.text((margin_x, footer_y), f"Source: {source} &nbsp;•&nbsp; ExtrovertNerd Tech Terminal", fill="#64748b", font=font_footer)
    draw.text((width - margin_x - 220, footer_y), "@extrovertNerd_news_bot", fill="#38bdf8", font=font_footer)

    # 10. Save Image
    if not output_path:
        sid = story.get("id") or str(abs(hash(raw_title)))[:10]
        output_path = os.path.join(CARDS_DIR, f"card_{str(sid)[:12]}.jpg")

    img.save(output_path, "JPEG", quality=92)
    return output_path
