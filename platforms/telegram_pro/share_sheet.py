"""
ExtrovertNerd Omni-Platform 1-Tap Share Sheet Engine
Generates pre-formatted, single-tap sharing URLs and keyboards for Telegram,
Twitter / X, LinkedIn, WhatsApp, and Slack/Discord markdown formats.
STRICT INSTITUTIONAL DESIGN: Zero emojis, clean institutional brackets.
"""

import urllib.parse
from typing import Dict, Any, List, Optional


def build_share_payloads(story: Dict[str, Any]) -> Dict[str, str]:
    """Generates optimized sharing text snippets and deep-link URLs for each target platform."""
    title = story.get("title", "Tech Breakthrough")
    cat = story.get("category", "Tech")
    summary = story.get("summary", "")
    sid = story.get("id") or str(abs(hash(title)))[:10]
    raw_link = str(story.get("link") or story.get("primary_url") or "").strip()
    ext_link = raw_link if raw_link.lower().startswith(("http://", "https://")) else ""
    bot_deep_link = f"https://t.me/extrovertNerd_news_bot?start=story_{str(sid)[:12]}"
    share_url = ext_link or bot_deep_link

    # Extract metrics summary if available
    metrics = story.get("metrics")
    metric_str = ""
    if isinstance(metrics, list) and metrics:
        metric_str = f" ({metrics[0]})"
    elif isinstance(metrics, str) and metrics.startswith("["):
        import json
        try:
            m_parsed = json.loads(metrics)
            if m_parsed:
                metric_str = f" ({m_parsed[0]})"
        except Exception:
            pass

    # 1. Telegram Chat Share URL
    tg_text = f"[{cat.upper()}] {title}{metric_str}\n\n{summary[:160]}...\n\nDeep Dive Dossier: {bot_deep_link}"
    tg_url = f"https://t.me/share/url?url={urllib.parse.quote(share_url)}&text={urllib.parse.quote(tg_text)}"

    # 2. Twitter / X Tweet Intent URL
    cat_tag = cat.replace(" ", "").replace("&", "")
    x_text = f"[{cat.upper()}] {title}{metric_str}\n\n{summary[:130]}...\n\nVia @extrovertNerd_news_bot #{cat_tag} #TechNews"
    x_url = f"https://twitter.com/intent/tweet?text={urllib.parse.quote(x_text)}&url={urllib.parse.quote(share_url)}"

    # 3. LinkedIn Share URL
    linkedin_url = f"https://www.linkedin.com/sharing/share-offsite/?url={urllib.parse.quote(share_url)}"

    # 4. WhatsApp Direct Share URL
    wa_text = f"*{title}*{metric_str}\n\n{summary[:180]}\n\nRead more: {bot_deep_link}"
    wa_url = f"https://api.whatsapp.com/send?text={urllib.parse.quote(wa_text)}"

    # 5. Markdown Snippet for Slack / Discord / Notion
    src_md = f"[Wire Source]({ext_link}) | " if ext_link else ""
    markdown_snippet = (
        f"**{title}**{metric_str}\n"
        f"> {summary}\n"
        f"{src_md}[ExtrovertNerd Terminal]({bot_deep_link})"
    )

    return {
        "telegram_url": tg_url,
        "twitter_url": x_url,
        "linkedin_url": linkedin_url,
        "whatsapp_url": wa_url,
        "markdown_snippet": markdown_snippet,
        "bot_deep_link": bot_deep_link
    }


def build_share_sheet_keyboard(story: Dict[str, Any], back_callback: str = "menu_main") -> Dict[str, Any]:
    """Builds an interactive Telegram inline keyboard offering 1-tap share destinations."""
    payloads = build_share_payloads(story)
    sid = str(story.get("id") or str(abs(hash(story.get("title", "")))))[:12]

    keyboard = [
        [
            {"text": "[Share via Telegram]", "url": payloads["telegram_url"]},
            {"text": "[Post to Twitter / X]", "url": payloads["twitter_url"]}
        ],
        [
            {"text": "[Share on LinkedIn]", "url": payloads["linkedin_url"]},
            {"text": "[Share to WhatsApp]", "url": payloads["whatsapp_url"]}
        ],
        [
            {"text": "[Copy Markdown Snippet]", "callback_data": f"copy_md_{sid}"},
            {"text": "[Audio Briefing]", "callback_data": f"play_audio_{sid}"}
        ],
        [
            {"text": "[Back]", "callback_data": back_callback}
        ]
    ]

    return {"inline_keyboard": keyboard}
