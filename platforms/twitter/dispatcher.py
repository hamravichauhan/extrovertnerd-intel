import os
import json
import requests
from typing import Dict, Any, List, Optional
from datetime import datetime, timezone
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
load_dotenv(os.path.join(BASE_DIR, ".env"))

TWITTER_BEARER_TOKEN = os.getenv("TWITTER_BEARER_TOKEN", "").strip()
TWITTER_WEBHOOK_URL = os.getenv("TWITTER_WEBHOOK_URL", "").strip()


def dispatch_twitter_thread(
    tweets: List[str],
    output_dir: Optional[str] = None
) -> Dict[str, Any]:
    """
    Dispatches a viral numbered 10-part thread to X / Twitter via Twitter API v2
    or external automation webhooks (Typefully / Buffer / Zapier).
    Operates in isolated sandbox: never halts main pipeline if credentials are unset.
    """
    result = {
        "platform": "twitter_x",
        "status": "ready_offline",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "tweet_count": len(tweets),
        "has_credentials": bool(TWITTER_BEARER_TOKEN or TWITTER_WEBHOOK_URL)
    }

    if not TWITTER_BEARER_TOKEN and not TWITTER_WEBHOOK_URL:
        result["message"] = "Twitter/X credentials not set (TWITTER_BEARER_TOKEN / WEBHOOK). Thread ready in exports."
        if output_dir:
            status_file = os.path.join(output_dir, "dispatch_status.json")
            with open(status_file, "w", encoding="utf-8") as f:
                json.dump(result, f, indent=2)
        return result

    # 1. Dispatch via Webhook if configured (Buffer/Typefully/Make)
    if TWITTER_WEBHOOK_URL:
        try:
            res = requests.post(
                TWITTER_WEBHOOK_URL,
                json={"thread": tweets, "source": "ExtrovertNerd Intelligence Engine"},
                timeout=15
            )
            if res.status_code in (200, 201, 204):
                result["status"] = "published_webhook"
                result["message"] = "Thread successfully forwarded to social webhook."
                return result
        except Exception as e:
            result["webhook_error"] = str(e)

    # 2. Dispatch sequentially via Twitter API v2
    if TWITTER_BEARER_TOKEN:
        try:
            url = "https://api.twitter.com/2/tweets"
            headers = {
                "Authorization": f"Bearer {TWITTER_BEARER_TOKEN}",
                "Content-Type": "application/json"
            }
            prev_tweet_id = None
            published_ids = []

            for tweet_text in tweets:
                payload = {"text": tweet_text[:280]}
                if prev_tweet_id:
                    payload["reply"] = {"in_reply_to_tweet_id": prev_tweet_id}

                res = requests.post(url, headers=headers, json=payload, timeout=15)
                if res.status_code == 201:
                    tid = res.json().get("data", {}).get("id")
                    published_ids.append(tid)
                    prev_tweet_id = tid
                else:
                    result["error"] = res.text
                    break

            if published_ids:
                result["status"] = "published"
                result["tweet_ids"] = published_ids
                result["message"] = f"Published {len(published_ids)}/{len(tweets)} tweets to X."
        except Exception as e:
            result["status"] = "failed"
            result["error"] = str(e)

    if output_dir:
        status_file = os.path.join(output_dir, "dispatch_status.json")
        with open(status_file, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2)

    return result
