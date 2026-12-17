"""
ExtrovertNerd LinkedIn Executive Carousel & Memorandum Dispatcher
Publishes an executive post and natively attached 7-page PDF carousel to LinkedIn
via LinkedIn REST API v2:
1. registerUpload (urn:li:digitalmediaRecipe:feedshare-document)
2. Binary PUT upload of the PDF deck
3. ugcPosts creation with shareMediaCategory: NATIVE_DOCUMENT (or NONE if no PDF file)
Operates in isolated sandbox: returns 'ready_offline' when credentials are unset.
STRICT DESIGN: Zero emojis, 100% ExtrovertNerd branded.
"""

import os
import json
import requests
from typing import Dict, Any, Optional
from datetime import datetime, timezone
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
load_dotenv(os.path.join(BASE_DIR, ".env"))


def _write_status(output_dir: Optional[str], result: Dict[str, Any]) -> None:
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)
        status_file = os.path.join(output_dir, "dispatch_status.json")
        with open(status_file, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2)


def _upload_linkedin_document(
    access_token: str,
    author_urn: str,
    pdf_path: str
) -> Optional[str]:
    """
    Executes LinkedIn 2-step document asset upload:
    1) POST /v2/assets?action=registerUpload
    2) PUT binary PDF bytes to the returned uploadUrl
    Returns the registered asset URN on success, or None on failure.
    """
    headers = {
        "Authorization": f"Bearer {access_token}",
        "X-Restli-Protocol-Version": "2.0.0",
        "Content-Type": "application/json"
    }
    register_url = "https://api.linkedin.com/v2/assets?action=registerUpload"
    register_payload = {
        "registerUploadRequest": {
            "recipes": ["urn:li:digitalmediaRecipe:feedshare-document"],
            "owner": author_urn,
            "serviceRelationships": [
                {
                    "relationshipType": "OWNER",
                    "identifier": "urn:li:userGeneratedContent"
                }
            ]
        }
    }

    reg_res = requests.post(register_url, headers=headers, json=register_payload, timeout=20)
    if reg_res.status_code not in (200, 201):
        raise RuntimeError(f"LinkedIn registerUpload failed ({reg_res.status_code}): {reg_res.text}")

    reg_data = reg_res.json().get("value", {})
    asset_urn = reg_data.get("asset")
    upload_mech = reg_data.get("uploadMechanism", {})
    upload_req = upload_mech.get("com.linkedin.digitalmedia.uploading.MediaUploadHttpRequest", {})
    upload_url = upload_req.get("uploadUrl")

    if not asset_urn or not upload_url:
        raise RuntimeError("LinkedIn registerUpload response missing asset URN or uploadUrl.")

    with open(pdf_path, "rb") as pdf_file:
        pdf_bytes = pdf_file.read()

    put_headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/pdf"
    }
    from webhook_engine import safe_http_request
    put_res = safe_http_request(
        requests.put,
        upload_url,
        max_redirects=0,
        require_https=True,
        headers=put_headers,
        data=pdf_bytes,
        timeout=60,
    )
    if put_res.status_code not in (200, 201):
        raise RuntimeError(f"LinkedIn binary PDF upload failed ({put_res.status_code}): {put_res.text}")

    return asset_urn


def dispatch_linkedin_deck_and_post(
    pdf_path: str,
    post_text: str,
    output_dir: Optional[str] = None,
    deck_title: str = "ExtrovertNerd Executive Tech Intelligence Briefing"
) -> Dict[str, Any]:
    """
    Publishes an executive post and attached PDF deck to LinkedIn via LinkedIn REST API v2.
    Operates in isolated sandbox: If credentials are not present, saves ready-to-publish
    payloads without halting or crashing the master pipeline.
    """
    access_token = os.getenv("LINKEDIN_ACCESS_TOKEN", "").strip()
    org_urn = os.getenv("LINKEDIN_ORG_URN", "").strip()
    person_urn = os.getenv("LINKEDIN_PERSON_URN", "").strip()
    author_urn = org_urn or person_urn

    result: Dict[str, Any] = {
        "platform": "linkedin",
        "status": "ready_offline",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "pdf_path": pdf_path,
        "has_credentials": bool(access_token and author_urn)
    }

    if not access_token or not author_urn:
        result["message"] = "LinkedIn credentials not set (LINKEDIN_ACCESS_TOKEN / URN). Post text & PDF ready in exports."
        _write_status(output_dir, result)
        return result

    try:
        asset_urn: Optional[str] = None
        if pdf_path and os.path.exists(pdf_path):
            asset_urn = _upload_linkedin_document(access_token, author_urn, pdf_path)
            result["asset_urn"] = asset_urn

        url = "https://api.linkedin.com/v2/ugcPosts"
        headers = {
            "Authorization": f"Bearer {access_token}",
            "X-Restli-Protocol-Version": "2.0.0",
            "Content-Type": "application/json"
        }

        if asset_urn:
            share_content: Dict[str, Any] = {
                "shareCommentary": {"text": post_text},
                "shareMediaCategory": "NATIVE_DOCUMENT",
                "media": [
                    {
                        "status": "READY",
                        "media": asset_urn,
                        "title": {"text": deck_title}
                    }
                ]
            }
        else:
            share_content = {
                "shareCommentary": {"text": post_text},
                "shareMediaCategory": "NONE"
            }

        payload = {
            "author": author_urn,
            "lifecycleState": "PUBLISHED",
            "specificContent": {
                "com.linkedin.ugc.ShareContent": share_content
            },
            "visibility": {
                "com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"
            }
        }

        res = requests.post(url, headers=headers, json=payload, timeout=20)
        if res.status_code in (200, 201):
            result["status"] = "published"
            result["post_id"] = res.json().get("id")
            result["document_attached"] = bool(asset_urn)
            result["message"] = "Successfully published to LinkedIn."
        else:
            result["status"] = "api_error"
            result["error"] = res.text
    except Exception as e:
        result["status"] = "failed"
        result["error"] = str(e)

    _write_status(output_dir, result)
    return result
