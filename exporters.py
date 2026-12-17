import os
from datetime import datetime
from typing import List, Dict, Any
from PIL import Image
from config import PAGE_HANDLE


def export_linkedin_pdf_carousel(carousel_folder: str, date_str: str) -> str:
    """
    Combines rendered 1080x1350 JPEG slides into a high-res LinkedIn PDF Carousel.
    LinkedIn treats multi-page PDFs as interactive swipeable carousels.
    """
    if not os.path.exists(carousel_folder):
        return ""

    slide_files = sorted([
        f for f in os.listdir(carousel_folder)
        if f.lower().endswith((".jpg", ".jpeg")) and f.startswith("slide_")
    ])

    if not slide_files:
        return ""

    pdf_filename = f"linkedin_carousel_{datetime.now().strftime('%Y%m%d')}.pdf"
    pdf_path = os.path.join(carousel_folder, pdf_filename)

    images = []
    first_image = None

    for f in slide_files:
        full_path = os.path.join(carousel_folder, f)
        img = Image.open(full_path).convert("RGB")
        if first_image is None:
            first_image = img
        else:
            images.append(img)

    if first_image:
        first_image.save(
            pdf_path,
            "PDF",
            resolution=100.0,
            save_all=True,
            append_images=images
        )
        print(f"📄 LinkedIn PDF Carousel generated: {pdf_path}")

    # Generate LinkedIn Post Copy
    copy_path = os.path.join(carousel_folder, "linkedin_post_copy.txt")
    copy_text = (
        f"⚡ TECH EXECUTIVE BRIEFING — {date_str}\n\n"
        f"The tech landscape moves fast. Here are the top developments you need to know today:\n\n"
        f"Swipe through the 10-slide document carousel below for the complete visual brief. ➡️\n\n"
        f"Key topics covered:\n"
        f"• Breakthroughs in foundation models and AI infrastructure\n"
        f"• Open-source developer velocity and enterprise security shifts\n"
        f"• Hardware, space exploration, and deeptech milestones\n\n"
        f"Which development impacts your roadmap the most? Share your thoughts below. 👇\n\n"
        f"#TechNews #ArtificialIntelligence #Technology #Innovation #Engineering #Leadership"
    )
    with open(copy_path, "w", encoding="utf-8") as f:
        f.write(copy_text)

    return pdf_path


def export_twitter_thread(top_10: List[Dict[str, Any]], date_str: str, output_folder: str) -> str:
    """
    Generates a numbered, high-engagement X/Twitter Thread.
    Ready to paste into Twitter, Typefully, or Buffer.
    """
    os.makedirs(output_folder, exist_ok=True)
    tweets = []

    # Tweet 1: Hook
    tweets.append(
        f"🚨 The 10 biggest things that happened in tech today ({date_str}):\n\n"
        f"A quick 2-minute recap so you don't have to scroll all day. 🧵👇"
    )

    # Tweets 2-11: Numbered breakdowns
    for idx, story in enumerate(top_10, start=1):
        title = story.get("title", "")
        summary = story.get("summary", "")
        source = story.get("source", "Source")
        link = story.get("link", "")
        why = story.get("why_it_matters", "")

        tweet_body = f"{idx}/10: {title}\n\n"
        if why:
            tweet_body += f"💡 Why it matters: {why}\n\n"
        elif summary:
            tweet_body += f"{summary}\n\n"

        if link:
            tweet_body += f"🔗 {link}\n"
        tweet_body += f"via {source}"
        tweets.append(tweet_body.strip())

    # Final Tweet: Call To Action
    tweets.append(
        f"That's a wrap for today's briefing!\n\n"
        f"1. Follow {PAGE_HANDLE} for daily tech & AI intelligence.\n"
        f"2. RT the first tweet if you found this valuable to share with your network! 🔄"
    )

    thread_file = os.path.join(output_folder, "twitter_thread.txt")
    with open(thread_file, "w", encoding="utf-8") as f:
        f.write("\n\n" + "=" * 50 + "\n\n".join(tweets) + "\n")

    print(f"🐦 Twitter Thread generated: {thread_file}")
    return thread_file


def export_daily_newsletter(
    top_stories: List[Dict[str, Any]],
    categorized_digest: Dict[str, List[Dict[str, Any]]],
    date_str: str,
    output_folder: str
) -> Dict[str, str]:
    """
    Generates a sponsor-ready, high-converting daily email newsletter
    in both Markdown (.md) and HTML (.html) formats for Beehiiv / Substack.
    """
    os.makedirs(output_folder, exist_ok=True)

    # 1. Build Markdown
    md_lines = [
        f"# ⚡ THE DAILY BYTE: Tech & AI Briefing",
        f"**Edition**: {date_str} | **Curated by**: {PAGE_HANDLE}",
        "",
        "---",
        "",
        "### 📢 SPONSOR SPOTLIGHT",
        "> *Your product or company could be featured here in front of thousands of engineers, founders, and tech professionals.*  ",
        "> [**Book a Sponsorship Slot**](https://example.com/sponsor)",
        "",
        "---",
        "",
        "## 🔥 TOP STORIES (THE BIG 3)",
        ""
    ]

    for idx, s in enumerate(top_stories[:3], start=1):
        md_lines.append(f"### {idx}. {s.get('title')}")
        if s.get("why_it_matters"):
            md_lines.append(f"**Why it matters:** {s.get('why_it_matters')}")
        md_lines.append(f"{s.get('summary', '')}")
        if s.get("link"):
            md_lines.append(f"👉 [Read full story on {s.get('source')}]({s.get('link')})")
        md_lines.append("")

    md_lines.append("---")
    md_lines.append("## 🌐 CATEGORY DIGEST (QUICK BITES)")
    md_lines.append("")

    for cat, items in categorized_digest.items():
        if not items:
            continue
        md_lines.append(f"### 📌 {cat}")
        for item in items[:4]:
            link_part = f" — [Source]({item.get('link')})" if item.get('link') else ""
            md_lines.append(f"- **{item.get('title')}**: {item.get('summary', '')}{link_part}")
        md_lines.append("")

    md_lines.extend([
        "---",
        "",
        "### 💬 That's all for today!",
        f"Hit reply and let us know what you think, or share this edition with your favorite nerd.",
        "",
        f"*Copyright © {datetime.now().year} {PAGE_HANDLE}. All rights reserved.*"
    ])

    md_content = "\n".join(md_lines)
    md_file = os.path.join(output_folder, "daily_newsletter.md")
    with open(md_file, "w", encoding="utf-8") as f:
        f.write(md_content)

    # 2. Build Clean HTML version
    html_lines = [
        "<!DOCTYPE html>",
        "<html><head><meta charset='utf-8'>",
        "<style>",
        "body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; line-height: 1.6; color: #1e293b; max-width: 640px; margin: 0 auto; padding: 20px; }",
        "h1 { color: #0f172a; border-bottom: 2px solid #e2e8f0; padding-bottom: 8px; }",
        "h2 { color: #1e3a8a; margin-top: 30px; border-left: 4px solid #3b82f6; padding-left: 10px; }",
        "h3 { color: #334155; margin-bottom: 4px; }",
        ".sponsor-box { background: #f8fafc; border: 1px dashed #cbd5e1; padding: 15px; border-radius: 8px; margin: 20px 0; }",
        ".story-card { margin-bottom: 20px; padding: 12px; background: #ffffff; border: 1px solid #e2e8f0; border-radius: 6px; }",
        ".why-box { background: #eff6ff; color: #1e40af; padding: 6px 10px; border-radius: 4px; font-size: 0.9em; margin: 6px 0; font-weight: 500; }",
        "a { color: #2563eb; text-decoration: none; font-weight: 500; }",
        "a:hover { text-decoration: underline; }",
        ".footer { margin-top: 40px; font-size: 0.85em; color: #64748b; text-align: center; border-top: 1px solid #e2e8f0; padding-top: 20px; }",
        "</style></head><body>",
        f"<h1>⚡ The Daily Byte</h1>",
        f"<p style='color: #64748b;'><strong>{date_str}</strong> | Executive Briefing by {PAGE_HANDLE}</p>",
        "<div class='sponsor-box'>",
        "<strong>📢 Sponsor Spotlight:</strong> Feature your product in front of thousands of tech professionals. <a href='https://example.com/sponsor'>Book here →</a>",
        "</div>",
        "<h2>🔥 Top Developments</h2>"
    ]

    import html as html_lib

    def _ex_esc(v):
        return html_lib.escape(str(v or ""), quote=True)

    def _ex_url(u):
        su = str(u or "").strip()
        return _ex_esc(su) if su.lower().startswith(("http://", "https://")) and "\n" not in su and "\r" not in su else ""

    for idx, s in enumerate(top_stories[:3], start=1):
        why_html = f"<div class='why-box'>💡 <strong>Why it matters:</strong> {_ex_esc(s.get('why_it_matters'))}</div>" if s.get('why_it_matters') else ""
        safe_link = _ex_url(s.get('link'))
        link_html = f"<br><a href='{safe_link}'>Read full story on {_ex_esc(s.get('source'))} →</a>" if safe_link else ""
        html_lines.append(
            f"<div class='story-card'>"
            f"<h3>{idx}. {_ex_esc(s.get('title'))}</h3>"
            f"{why_html}"
            f"<p>{_ex_esc(s.get('summary', ''))}{link_html}</p>"
            f"</div>"
        )

    html_lines.append("<h2>🌐 Categorized Intelligence</h2>")
    for cat, items in categorized_digest.items():
        if not items:
            continue
        html_lines.append(f"<h3>📌 {_ex_esc(cat)}</h3><ul>")
        for item in items[:4]:
            safe_item_url = _ex_url(item.get('link'))
            link_part = f" — <a href='{safe_item_url}'>Source</a>" if safe_item_url else ""
            html_lines.append(f"<li><strong>{_ex_esc(item.get('title'))}</strong>: {_ex_esc(item.get('summary', ''))}{link_part}</li>")
        html_lines.append("</ul>")

    html_lines.extend([
        "<div class='footer'>",
        f"<p>Curated automatically with ExtrovertNerd Intelligence Engine for {PAGE_HANDLE}.</p>",
        "</div></body></html>"
    ])

    html_content = "\n".join(html_lines)
    html_file = os.path.join(output_folder, "daily_newsletter.html")
    with open(html_file, "w", encoding="utf-8") as f:
        f.write(html_content)

    print(f"📧 Daily Newsletter exported: {md_file} & {html_file}")
    return {"markdown": md_file, "html": html_file}
