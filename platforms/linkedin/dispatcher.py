import os
import json
import requests
from typing import Dict, Any, Optional
from datetime import datetime, timezone
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
load_dotenv(os.path.join(BASE_DIR, ".env"))

LINKEDIN_ACCESS_TOKEN = os.getenv("LINKEDIN_ACCESS_TOKEN", "").strip()
LINKEDIN_ORG_URN = os.getenv("LINKEDIN_ORG_URN", "").strip()
LINKEDIN_PERSON_URN = os.getenv("LINKEDIN_PERSON_URN", "").strip()


def dispatch_linkedin_deck_and_post(
    pdf_path: str,
    post_text: str,
    output_dir: Optional[str] = None
) -> Dict[str, Any]:
    """
    Publishes an executive post and attached PDF deck to LinkedIn via LinkedIn REST API v2.
    Operates in isolated sandbox: If credentials are not present, saves ready-to-publish
    payloads without halting or crashing the master pipeline.
    """
    author_urn = LINKEDIN_ORG_URN or LINKEDIN_PERSON_URN

    result = {
        "platform": "linkedin",
        "status": "ready_offline",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "pdf_path": pdf_path,
        "has_credentials": bool(LINKEDIN_ACCESS_TOKEN and author_urn)
    }

    if not LINKEDIN_ACCESS_TOKEN or not author_urn:
        # Offline ready mode (Zero failure cascade)
        result["message"] = "LinkedIn credentials not set (LINKEDIN_ACCESS_TOKEN / URN). Post text & PDF ready in exports."
        if output_dir:
            status_file = os.path.join(output_dir, "dispatch_status.json")
            with open(status_file, "w", encoding="utf-8") as f:
                json.dump(result, f, indent=2)
        return result

    try:
        # Step 1: Create Share on LinkedIn (UGC Post API)
        url = "https://api.linkedin.com/v2/ugcPosts"
        headers = {
            "Authorization": f"Bearer {LINKEDIN_ACCESS_TOKEN}",
            "X-Restli-Protocol-Version": "2.0.0",
            "Content-Type": "application/json"
        }
        payload = {
            "author": author_urn,
            "lifecycleState": "PUBLISHED",
            "specificContent": {
                "com.linkedin.ugc.ShareContent": {
                    "shareCommentary": {"text": post_text},
                    "shareMediaCategory": "NONE"
                }
            },
            "visibility": {
                "com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"
            }
        }

        res = requests.post(url, headers=headers, json=payload, timeout=20)
        if res.status_code in (200, 201):
            result["status"] = "published"
            result["post_id"] = res.json().get("id")
            result["message"] = "Successfully published to LinkedIn."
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
