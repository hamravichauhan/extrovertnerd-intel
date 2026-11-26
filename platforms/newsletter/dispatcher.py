"""
ExtrovertNerd Live Email Newsletter Dispatcher
Supports:
1. Webhook (Make / Zapier / Substack proxy)
2. Beehiiv API v2
3. Resend API (emails endpoint)
4. Mailgun API (v3 messages endpoint)
Operates in isolated sandbox: returns 'ready_offline' when credentials are unset.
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


def _get_subscriber_emails(limit: int = 500) -> List[str]:
    """Fetches active newsletter subscriber emails from tech_vault.db if available."""
    try:
        from vault import get_db_connection
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT email FROM subscribers ORDER BY subscribed_at DESC LIMIT ?", (limit,))
        emails = [r[0] for r in cur.fetchall() if r[0]]
        conn.close()
        return emails
    except Exception:
        return []


def _write_status(output_dir: Optional[str], result: Dict[str, Any]) -> None:
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)
        status_file = os.path.join(output_dir, "dispatch_status.json")
        with open(status_file, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2)


def dispatch_newsletter_edition(
    subject: str,
    html_content: str,
    output_dir: Optional[str] = None,
    markdown_content: str = "",
    recipients: Optional[List[str]] = None
) -> Dict[str, Any]:
    """
    Publishes the daily email edition via Webhook, Beehiiv API v2, Resend API, or Mailgun API.
    Operates in isolated sandbox: never halts main pipeline if credentials are unset.
    """
    beehiiv_key = os.getenv("BEEHIIV_API_KEY", "").strip()
    beehiiv_pub_id = os.getenv("BEEHIIV_PUBLICATION_ID", "").strip()
    webhook_url = os.getenv("NEWSLETTER_WEBHOOK_URL", "").strip()
    resend_key = os.getenv("RESEND_API_KEY", "").strip()
    resend_from = os.getenv("RESEND_FROM_EMAIL", "intel@extrovertnerd.com").strip()
    mailgun_key = os.getenv("MAILGUN_API_KEY", "").strip()
    mailgun_domain = os.getenv("MAILGUN_DOMAIN", "").strip()
    mailgun_from = os.getenv("MAILGUN_FROM_EMAIL", f"intel@{mailgun_domain or 'extrovertnerd.com'}").strip()

    has_beehiiv = bool(beehiiv_key and beehiiv_pub_id)
    has_resend = bool(resend_key)
    has_mailgun = bool(mailgun_key and mailgun_domain)
    has_webhook = bool(webhook_url)

    result: Dict[str, Any] = {
        "platform": "newsletter",
        "status": "ready_offline",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "subject": subject,
        "provider": "none",
        "has_credentials": bool(has_webhook or has_beehiiv or has_resend or has_mailgun)
    }

    if not result["has_credentials"]:
        result["message"] = (
            "Newsletter credentials not set (RESEND_API_KEY, MAILGUN_API_KEY, BEEHIIV_API_KEY, or WEBHOOK). "
            "HTML & MD ready in exports."
        )
        _write_status(output_dir, result)
        return result

    # 1. Dispatch to Webhook (Make / Zapier / Substack proxy)
    if has_webhook:
        try:
            res = requests.post(
                webhook_url,
                json={"subject": subject, "html": html_content, "markdown": markdown_content},
                timeout=15
            )
            if res.status_code in (200, 201, 204):
                result["status"] = "published_webhook"
                result["provider"] = "webhook"
                result["message"] = "Newsletter draft pushed to automation webhook."
                _write_status(output_dir, result)
                return result
        except Exception as e:
            result["webhook_error"] = str(e)

    # 2. Dispatch to Beehiiv API v2
    if has_beehiiv:
        try:
            url = f"https://api.beehiiv.com/v2/publications/{beehiiv_pub_id}/posts"
            headers = {
                "Authorization": f"Bearer {beehiiv_key}",
                "Content-Type": "application/json"
            }
            payload = {
                "title": subject,
                "subtitle": "Daily Autonomous Tech & AI Intelligence Briefing",
                "html_body": html_content,
                "status": "draft"
            }
            res = requests.post(url, headers=headers, json=payload, timeout=20)
            if res.status_code in (200, 201):
                result["status"] = "published_draft"
                result["provider"] = "beehiiv"
                result["post_id"] = res.json().get("data", {}).get("id")
                result["message"] = "Newsletter edition drafted on Beehiiv."
                _write_status(output_dir, result)
                return result
            else:
                result["status"] = "api_error"
                result["provider"] = "beehiiv"
                result["error"] = res.text
        except Exception as e:
            result["status"] = "failed"
            result["provider"] = "beehiiv"
            result["error"] = str(e)

    # Resolve recipient list for direct SMTP/API providers (Resend / Mailgun)
    target_emails = recipients if recipients is not None else _get_subscriber_emails()
    if not target_emails:
        default_to = os.getenv("NEWSLETTER_TEST_RECIPIENT", "").strip()
        if default_to:
            target_emails = [default_to]

    # 3. Dispatch via Resend API
    if has_resend:
        if not target_emails:
            result["status"] = "ready_no_recipients"
            result["provider"] = "resend"
            result["message"] = "Resend API key configured, but no subscribers found in vault."
            _write_status(output_dir, result)
            return result
        try:
            url = "https://api.resend.com/emails"
            headers = {
                "Authorization": f"Bearer {resend_key}",
                "Content-Type": "application/json"
            }
            payload = {
                "from": resend_from,
                "to": target_emails[:50],
                "subject": subject,
                "html": html_content,
                "text": markdown_content or subject
            }
            res = requests.post(url, headers=headers, json=payload, timeout=20)
            if res.status_code in (200, 201):
                result["status"] = "published"
                result["provider"] = "resend"
                result["email_id"] = res.json().get("id")
                result["recipient_count"] = len(target_emails[:50])
                result["message"] = f"Newsletter dispatched via Resend to {len(target_emails[:50])} recipient(s)."
                _write_status(output_dir, result)
                return result
            else:
                result["status"] = "api_error"
                result["provider"] = "resend"
                result["error"] = res.text
        except Exception as e:
            result["status"] = "failed"
            result["provider"] = "resend"
            result["error"] = str(e)

    # 4. Dispatch via Mailgun API
    if has_mailgun:
        if not target_emails:
            result["status"] = "ready_no_recipients"
            result["provider"] = "mailgun"
            result["message"] = "Mailgun API key configured, but no subscribers found in vault."
            _write_status(output_dir, result)
            return result
        try:
            url = f"https://api.mailgun.net/v3/{mailgun_domain}/messages"
            data = {
                "from": mailgun_from,
                "to": target_emails[:50],
                "subject": subject,
                "html": html_content,
                "text": markdown_content or subject
            }
            res = requests.post(url, auth=("api", mailgun_key), data=data, timeout=20)
            if res.status_code in (200, 201):
                result["status"] = "published"
                result["provider"] = "mailgun"
                result["message_id"] = res.json().get("id")
                result["recipient_count"] = len(target_emails[:50])
                result["message"] = f"Newsletter dispatched via Mailgun to {len(target_emails[:50])} recipient(s)."
                _write_status(output_dir, result)
                return result
            else:
                result["status"] = "api_error"
                result["provider"] = "mailgun"
                result["error"] = res.text
        except Exception as e:
            result["status"] = "failed"
            result["provider"] = "mailgun"
            result["error"] = str(e)

    _write_status(output_dir, result)
    return result
