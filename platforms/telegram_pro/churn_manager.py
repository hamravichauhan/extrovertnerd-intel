import os
import requests
from typing import List, Dict, Any
from platforms.telegram_pro.config import TELEGRAM_PRO_BOT_TOKEN
from platforms.telegram_pro.database import get_expired_active_subscriptions, mark_subscription_expired
from security import mask_secret

TELEGRAM_API_BASE = "https://api.telegram.org/bot"


def revoke_channel_access(channel_id: str, user_id: int) -> bool:
    """
    Removes user from private channel by kicking them and immediately unbanning
    so they can re-join whenever they renew.
    """
    if not TELEGRAM_PRO_BOT_TOKEN or not channel_id or not user_id:
        return False

    url_ban = f"{TELEGRAM_API_BASE}{TELEGRAM_PRO_BOT_TOKEN}/banChatMember"
    url_unban = f"{TELEGRAM_API_BASE}{TELEGRAM_PRO_BOT_TOKEN}/unbanChatMember"

    try:
        # Step 1: Remove from channel
        res1 = requests.post(url_ban, json={"chat_id": channel_id, "user_id": user_id}, timeout=6)
        # Step 2: Unban so re-invite works upon renewal
        requests.post(url_unban, json={"chat_id": channel_id, "user_id": user_id}, timeout=6)
        return res1.status_code == 200
    except Exception as e:
        print(f"[-] Access revocation notice ({channel_id}, user {user_id}): {e}")
        return False


def run_churn_cycle() -> Dict[str, int]:
    """
    Scans for expired subscriptions, revokes channel access,
    and updates subscriber records in the database.
    """
    expired_list = get_expired_active_subscriptions()
    stats = {"processed": 0, "revoked": 0, "errors": 0}

    for sub in expired_list:
        sub_id = sub["id"]
        user_id = sub["telegram_user_id"]
        channel_id = sub["channel_id"]

        try:
            if channel_id and channel_id != "pending_channel":
                revoked = revoke_channel_access(channel_id, user_id)
                if revoked:
                    stats["revoked"] += 1

            mark_subscription_expired(sub_id)
            stats["processed"] += 1
        except Exception:
            stats["errors"] += 1

    return stats


if __name__ == "__main__":
    print("Running Pro Subscription Churn Cycle...")
    res = run_churn_cycle()
    print("Churn Cycle Result:", res)
