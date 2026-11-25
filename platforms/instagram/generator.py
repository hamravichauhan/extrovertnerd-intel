import os
import shutil
from datetime import datetime
from typing import List, Dict, Any
from generator import build_cover_card, build_carousel_slide
from caption_generator import generate_instagram_caption
from config import PAGE_HANDLE


def build_instagram_carousel(top_10: List[Dict[str, Any]], date_str: str, output_folder: str) -> Dict[str, Any]:
    """
    Renders the dedicated 11-slide Instagram visual carousel (1 cover + 10 ranked slides)
    using the luxury editorial dark-glass styling tailored for mobile Instagram scrollers.
    """
    os.makedirs(output_folder, exist_ok=True)
    slides_dir = os.path.join(output_folder, "slides")
    os.makedirs(slides_dir, exist_ok=True)

    # 1. Slide 1: Cover Card
    cover_path = os.path.join(slides_dir, "slide_01_cover.jpg")
    build_cover_card(top_10, date_str, cover_path)

    # 2. Slides 2-11: Ranked Story Cards
    rendered_slides = [cover_path]
    for idx, story in enumerate(top_10, start=1):
        slide_path = os.path.join(slides_dir, f"slide_{idx+1:02d}_rank_{idx:02d}.jpg")
        build_carousel_slide(story, slide_index=idx, total_slides=len(top_10), output_path=slide_path)
        rendered_slides.append(slide_path)

    # 3. Master Instagram Caption
    caption_lines = [
        f"🚨 TECH & AI BRIEFING — {date_str}",
        "",
        "Top 10 ranked developments in technology today:",
        ""
    ]
    for idx, s in enumerate(top_10[:10], start=1):
        caption_lines.append(f"{idx:02d}. {s['title']}")

    caption_lines.extend([
        "",
        "━━━━━━━━━━━━━━━━━━━━━",
        "Which story are you tracking? Drop your take below. 👇",
        "",
        f"Follow {PAGE_HANDLE} for daily tech briefings, nerd-tier breakdowns, and intelligence digests.",
        "",
        ".",
        "#extrovernerd #TechNews #DailyBrief #Top10 #AI #Technology #Gadgets"
    ])
    caption = "\n".join(caption_lines)

    caption_file = os.path.join(output_folder, "instagram_caption.txt")
    with open(caption_file, "w", encoding="utf-8") as f:
        f.write(caption)

    print(f"📸 Instagram 11-Slide Carousel generated in: {slides_dir}")
    print(f"📝 Instagram Caption generated in: {caption_file}")

    return {
        "slides_folder": slides_dir,
        "caption_file": caption_file,
        "caption_text": caption,
        "slide_count": len(rendered_slides)
    }
