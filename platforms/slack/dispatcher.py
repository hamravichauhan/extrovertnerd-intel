"""
ExtrovertNerd Slack Enterprise Webhook Dispatcher
Delivers clean institutional briefings to agency/enterprise Slack channels.
Operates in isolated sandbox: returns 'ready_offline' when SLACK_WEBHOOK_URL is unset.
STRICT DESIGN: Zero emojis, 100% ExtrovertNerd branded.
"""

import os
import json
import requests
from typing import Dict, Any, List, Optional
from datetime import datetime, timezone
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
load_dotenv(os.path.join(BASE_DIR, ".env"))


def dispatch_slack_briefing(
    title: str,
    summary: str,
    metrics: Optional[List[str]] = None,
    link: str = "",
    webhook_url: Optional[str] = None,
    output_dir: Optional[str] = None
) -> Dict[str, Any]:
    """Dispatches a high-signal briefing card to a Slack Incoming Webhook."""
    target_url = (webhook_url or os.getenv("SLACK_WEBHOOK_URL", "")).strip()
    result: Dict[str, Any] = {
        "platform": "slack",
        "status": "ready_offline",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "has_credentials": bool(target_url)
    }

    if not target_url:
        result["message"] = "Slack webhook not configured (SLACK_WEBHOOK_URL). Payload ready in exports."
        if output_dir:
            os.makedirs(output_dir, exist_ok=True)
            with open(os.path.join(output_dir, "slack_dispatch_status.json"), "w", encoding="utf-8") as f:
                json.dump(result, f, indent=2)
        return result

    metrics_str = " | ".join(metrics[:4]) if metrics else "N/A"
    text_msg = (
        f"[EXTROVERTNERD INTELLIGENCE BRIEF]\n"
        f"*{title}*\n"
        f"{summary}\n"
        f"Metrics: `{metrics_str}`\n"
    )
    if link:
        text_msg += f"Source: {link}"

    try:
        from webhook_engine import safe_http_request
        res = safe_http_request(
            requests.post,
            target_url,
            max_redirects=0,
            require_https=(os.getenv("ENV", "dev").lower() == "production"),
            fail_closed_dns=(os.getenv("ENV", "dev").lower() == "production"),
            json={"text": text_msg},
            timeout=15,
        )
        if res.status_code in (200, 201, 204):
            result["status"] = "published"
            result["message"] = "Briefing delivered to Slack workspace."
        else:
            result["status"] = "api_error"
            result["error"] = f"Slack webhook returned HTTP {res.status_code}"
    except Exception as e:
        result["status"] = "failed"
        result["error"] = str(e)

    if output_dir:
        os.makedirs(output_dir, exist_ok=True)
        with open(os.path.join(output_dir, "slack_dispatch_status.json"), "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2)

    return result
