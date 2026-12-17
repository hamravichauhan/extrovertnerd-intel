import os
import html as html_lib
from datetime import datetime
from typing import List, Dict, Any
from config import PAGE_HANDLE


def _esc(val: Any) -> str:
    return html_lib.escape(str(val or ""), quote=True)


def _safe_http_url(url: Any) -> str:
    s = str(url or "").strip()
    if s.lower().startswith(("http://", "https://")) and "\n" not in s and "\r" not in s:
        return html_lib.escape(s, quote=True)
    return ""


def build_daily_newsletter(
    top_stories: List[Dict[str, Any]],
    categorized_digest: Dict[str, List[Dict[str, Any]]],
    date_str: str,
    output_folder: str
) -> Dict[str, str]:
    """
    Renders an isolated, sponsor-ready Daily Email Newsletter
    in both Markdown (.md) and responsive HTML (.html) formats.
    """
    os.makedirs(output_folder, exist_ok=True)

    # 1. Build Markdown (.md)
    md_lines = [
        f"# [EXTROVERTNERD INTELLIGENCE BRIEFING]",
        f"**Date**: {date_str} | **Publisher**: {PAGE_HANDLE}",
        "",
        "---",
        "",
        "### [SPONSOR SPOTLIGHT]",
        "> *Reach 10,000+ software engineers, founders, and tech executives.*  ",
        "> [**Reserve Your Sponsorship Slot**](https://example.com/sponsor)",
        "",
        "---",
        "",
        "## [TOP STRATEGIC DEVELOPMENTS]",
        ""
    ]

    for idx, s in enumerate(top_stories[:3], start=1):
        md_lines.append(f"### {idx}. {s.get('title')}")
        if s.get("why_it_matters"):
            md_lines.append(f"**Strategic Impact:** {s.get('why_it_matters')}")
        
        if s.get("metrics"):
            md_lines.append(f"**Key Metrics:** {', '.join(s['metrics'])}")

        if s.get("key_quotes"):
            md_lines.append(f"> **Executive Quote:** *\"{s['key_quotes'][0]}\"*")
        
        # Chronological Story Arc Timeline in Markdown
        if s.get("arc_timeline") and len(s["arc_timeline"]) > 1:
            md_lines.append(f"> **Developing Story Arc ({len(s['arc_timeline'])} Chapters):**")
            for ch in s["arc_timeline"]:
                md_lines.append(f"> - *{ch['date']}* [{ch['source']}]: {ch['title']}")
            md_lines.append("")

        md_lines.append(f"{s.get('summary', '')}")
        md_safe_url = str(s.get("link") or "").strip()
        if md_safe_url.lower().startswith(("http://", "https://")) and "\n" not in md_safe_url and "\r" not in md_safe_url:
            md_lines.append(f"[Read full article on {s.get('source')}]({md_safe_url})")
        md_lines.append("")

    md_lines.append("---")
    md_lines.append("## [CATEGORY RADAR]")
    md_lines.append("")

    for cat, items in categorized_digest.items():
        if not items:
            continue
        md_lines.append(f"### [{cat}]")
        for item in items[:4]:
            ilink = str(item.get("link") or "").strip()
            valid_ilink = ilink if ilink.lower().startswith(("http://", "https://")) and "\n" not in ilink and "\r" not in ilink else ""
            link_part = f" — [Source]({valid_ilink})" if valid_ilink else ""
            md_lines.append(f"- **{item.get('title')}**: {item.get('summary', '')}{link_part}")
        md_lines.append("")

    md_lines.extend([
        "---",
        "",
        "### [Feedback & Inquiries]",
        "Hit reply to tell us which story surprised you today.",
        "",
        f"*Curated autonomously by ExtrovertNerd Intelligence Engine for {PAGE_HANDLE}.*"
    ])

    md_file = os.path.join(output_folder, "daily_newsletter.md")
    with open(md_file, "w", encoding="utf-8") as f:
        f.write("\n".join(md_lines))

    # 2. Build Responsive HTML (.html)
    html_lines = [
        "<!DOCTYPE html>",
        "<html><head><meta charset='utf-8'>",
        "<style>",
        "body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; line-height: 1.6; color: #1e293b; max-width: 640px; margin: 0 auto; padding: 20px; }",
        "h1 { color: #0f172a; border-bottom: 2px solid #e2e8f0; padding-bottom: 8px; }",
        "h2 { color: #1e3a8a; margin-top: 30px; border-left: 4px solid #3b82f6; padding-left: 10px; }",
        ".sponsor-card { background: #f8fafc; border: 1px dashed #cbd5e1; padding: 16px; border-radius: 8px; margin: 20px 0; }",
        ".story-block { margin-bottom: 24px; padding: 16px; background: #ffffff; border: 1px solid #e2e8f0; border-radius: 8px; }",
        ".why-box { background: #eff6ff; color: #1e40af; padding: 8px 12px; border-radius: 6px; font-size: 0.9em; margin: 8px 0; font-weight: 500; }",
        "a { color: #2563eb; text-decoration: none; font-weight: 500; }",
        ".footer { margin-top: 40px; font-size: 0.85em; color: #64748b; text-align: center; border-top: 1px solid #e2e8f0; padding-top: 20px; }",
        "</style></head><body>",
        f"<h1>ExtrovertNerd Intelligence Briefing</h1>",
        f"<p style='color: #64748b;'><strong>{_esc(date_str)}</strong> | Executive Briefing by {_esc(PAGE_HANDLE)}</p>",
        "<div class='sponsor-card'>",
        "<strong>Sponsor Spotlight:</strong> Reach 10,000+ tech leaders and developers. <a href='https://example.com/sponsor'>Book here -></a>",
        "</div>",
        "<h2>Top Strategic Developments</h2>"
    ]

    for idx, s in enumerate(top_stories[:3], start=1):
        why_html = f"<div class='why-box'><strong>Strategic Impact:</strong> {_esc(s.get('why_it_matters'))}</div>" if s.get('why_it_matters') else ""
        metrics_html = (
            f"<div style='background: #f1f5f9; color: #0f172a; padding: 6px 12px; border-radius: 6px; font-size: 0.88em; margin: 6px 0; font-weight: 600;'>"
            f"<strong>Key Metrics:</strong> {', '.join(_esc(m) for m in s['metrics'])}</div>"
        ) if s.get('metrics') else ""
        quote_html = (
            f"<blockquote style='border-left: 3px solid #0284c7; margin: 8px 0; padding-left: 10px; color: #475569; font-style: italic;'>"
            f"\"{_esc(s['key_quotes'][0])}\"</blockquote>"
        ) if s.get('key_quotes') else ""
        safe_link = _safe_http_url(s.get('link'))
        link_html = f"<br><a href='{safe_link}'>Read full story on {_esc(s.get('source'))} -></a>" if safe_link else ""

        timeline_html = ""
        if s.get("arc_timeline") and len(s["arc_timeline"]) > 1:
            timeline_items = "".join(
                [
                    f"<li><strong>{_esc(ch.get('date'))}</strong> <em>[{_esc(ch.get('source'))}]</em>: {_esc(ch.get('title'))}</li>"
                    for ch in s["arc_timeline"]
                ]
            )
            timeline_html = (
                f"<div style='background: #f8fafc; border-left: 3px solid #6366f1; padding: 10px 14px; margin: 10px 0; font-size: 0.88em; border-radius: 4px;'>"
                f"<strong>Developing Story Arc ({len(s['arc_timeline'])} Chapters):</strong>"
                f"<ul style='margin: 6px 0 0 16px; padding: 0;'>{timeline_items}</ul></div>"
            )

        html_lines.append(
            f"<div class='story-block'>"
            f"<h3>{idx}. {_esc(s.get('title'))}</h3>"
            f"{why_html}"
            f"{metrics_html}"
            f"{quote_html}"
            f"{timeline_html}"
            f"<p>{_esc(s.get('summary', ''))}{link_html}</p>"
            f"</div>"
        )

    html_lines.append("<h2>Category Radar</h2>")
    for cat, items in categorized_digest.items():
        if not items:
            continue
        html_lines.append(f"<h3>{_esc(cat)}</h3><ul>")
        for item in items[:4]:
            item_link = _safe_http_url(item.get('link'))
            link_part = f" — <a href='{item_link}'>Source</a>" if item_link else ""
            html_lines.append(f"<li><strong>{_esc(item.get('title'))}</strong>: {_esc(item.get('summary', ''))}{link_part}</li>")
        html_lines.append("</ul>")

    html_lines.extend([
        "<div class='footer'>",
        f"<p>Curated automatically with ExtrovertNerd Intelligence Engine for {_esc(PAGE_HANDLE)}.</p>",
        "</div></body></html>"
    ])

    html_file = os.path.join(output_folder, "daily_newsletter.html")
    with open(html_file, "w", encoding="utf-8") as f:
        f.write("\n".join(html_lines))

    print(f"[OK] Newsletter generated: {md_file} & {html_file}")
    return {"markdown": md_file, "html": html_file}
