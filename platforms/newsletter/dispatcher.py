import os
import json
import requests
from typing import Dict, Any, Optional
from datetime import datetime, timezone
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
load_dotenv(os.path.join(BASE_DIR, ".env"))

BEEHIIV_API_KEY = os.getenv("BEEHIIV_API_KEY", "").strip()
BEEHIIV_PUB_ID = os.getenv("BEEHIIV_PUBLICATION_ID", "").strip()
NEWSLETTER_WEBHOOK_URL = os.getenv("NEWSLETTER_WEBHOOK_URL", "").strip()


def dispatch_newsletter_edition(
    subject: str,
    html_content: str,
    output_dir: Optional[str] = None
) -> Dict[str, Any]:
    """
    Publishes the daily email edition to Beehiiv API v2 or external newsletter webhook.
    Operates in isolated sandbox: never halts main pipeline if credentials are unset.
    """
    result = {
        "platform": "newsletter",
        "status": "ready_offline",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "subject": subject,
        "has_credentials": bool((BEEHIIV_API_KEY and BEEHIIV_PUB_ID) or NEWSLETTER_WEBHOOK_URL)
    }

    if not result["has_credentials"]:
        result["message"] = "Newsletter credentials not set (BEEHIIV_API_KEY or WEBHOOK). HTML & MD ready in exports."
        if output_dir:
            status_file = os.path.join(output_dir, "dispatch_status.json")
            with open(status_file, "w", encoding="utf-8") as f:
                json.dump(result, f, indent=2)
        return result

    # 1. Dispatch to Webhook (Make / Zapier / Substack proxy)
    if NEWSLETTER_WEBHOOK_URL:
        try:
            res = requests.post(
                NEWSLETTER_WEBHOOK_URL,
                json={"subject": subject, "html": html_content},
                timeout=15
            )
            if res.status_code in (200, 201, 204):
                result["status"] = "published_webhook"
                result["message"] = "Newsletter draft pushed to automation webhook."
                return result
        except Exception as e:
            result["webhook_error"] = str(e)

    # 2. Dispatch to Beehiiv API v2
    if BEEHIIV_API_KEY and BEEHIIV_PUB_ID:
        try:
            url = f"https://api.beehiiv.com/v2/publications/{BEEHIIV_PUB_ID}/posts"
            headers = {
                "Authorization": f"Bearer {BEEHIIV_API_KEY}",
                "Content-Type": "application/json"
            }
            payload = {
                "title": subject,
                "subtitle": "Daily Autonomous Tech & AI Intelligence Briefing",
                "html_body": html_content,
                "status": "draft"  # Safe default: drafts edition for human review or auto-send
            }
            res = requests.post(url, headers=headers, json=payload, timeout=20)
            if res.status_code in (200, 201):
                result["status"] = "published_draft"
                result["post_id"] = res.json().get("data", {}).get("id")
                result["message"] = "Newsletter edition drafted on Beehiiv."
            else:
                result["status"] = "api_error"
                result["error"] = res.text
        except Exception as e:
            result["status"] = "failed"
            result["error"] = str(e)

    if output_dir:
        status_file = os.path.join(output_dir, "dispatch_status.json")
        with open(status_file, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2)

    return result
