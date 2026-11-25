import os
import json
import time
import secrets
from datetime import datetime, timezone
from typing import Dict, Any, Optional
from fastapi import Header, Query, HTTPException, status
from config import DATA_DIR

KEYS_FILE = os.path.join(DATA_DIR, "api_keys.json")

# Default Tier Limits (Daily Request Quotas)
TIER_LIMITS = {
    "free": 100,            # 100 requests per day (Community / Hobbyist)
    "pro": 10000,           # 10,000 requests per day ($49/mo Developer Tier)
    "enterprise": 1000000,  # 1M requests per day (Institutional / B2B)
    "admin": 1000000        # Unlimited Admin access
}

TIER_RANKS = {
    "free": 1,
    "pro": 2,
    "enterprise": 3,
    "admin": 4
}

# In-memory rate limiting tracker: { "key:YYYY-MM-DD": request_count }
_USAGE_COUNTER: Dict[str, int] = {}


def _load_keys() -> Dict[str, Dict[str, Any]]:
    """Loads existing API keys or initializes with pre-configured developer test keys."""
    if os.path.exists(KEYS_FILE):
        try:
            with open(KEYS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass

    # Default starter keys for testing & out-of-the-box operation
    default_keys = {
        "agy_free_dev_001": {
            "tier": "free",
            "owner": "community_dev@extrovertnerd.io",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "daily_limit": TIER_LIMITS["free"]
        },
        "agy_pro_live_778": {
            "tier": "pro",
            "owner": "pro_subscriber@techradar.io",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "daily_limit": TIER_LIMITS["pro"]
        },
        "agy_ent_vip_990": {
            "tier": "enterprise",
            "owner": "institutional_quant@venturefund.com",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "daily_limit": TIER_LIMITS["enterprise"]
        },
        "agy_admin_master_secret": {
            "tier": "admin",
            "owner": "system_admin@extrovertnerd.io",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "daily_limit": TIER_LIMITS["admin"]
        }
    }
    _save_keys(default_keys)
    return default_keys


def _save_keys(keys_data: Dict[str, Dict[str, Any]]):
    """Safely writes API keys to data/api_keys.json."""
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(KEYS_FILE, "w", encoding="utf-8") as f:
        json.dump(keys_data, f, indent=2)


def generate_new_api_key(tier: str = "free", owner: str = "new_user@example.com") -> Dict[str, Any]:
    """Generates a secure, cryptographically random API key and persists it."""
    tier_clean = tier.lower()
    if tier_clean not in TIER_LIMITS:
        raise ValueError(f"Invalid tier '{tier}'. Must be one of: {list(TIER_LIMITS.keys())}")

    prefix = f"agy_{tier_clean}_"
    token = prefix + secrets.token_hex(16)

    keys = _load_keys()
    keys[token] = {
        "tier": tier_clean,
        "owner": owner,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "daily_limit": TIER_LIMITS[tier_clean]
    }
    _save_keys(keys)

    return {
        "api_key": token,
        "tier": tier_clean,
        "owner": owner,
        "daily_limit": TIER_LIMITS[tier_clean]
    }


def authenticate_api_key(
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    api_key_query: Optional[str] = Query(None, alias="api_key"),
    min_tier: str = "free"
) -> Dict[str, Any]:
    """
    FastAPI dependency that enforces API key authentication, tier gating,
    and rolling daily rate limit quotas.
    Returns the key metadata dict or raises HTTP 401 / 403 / 429.
    """
    key = x_api_key or api_key_query

    # Allow public unauthenticated access for standard sample discovery
    if not key:
        # Default unauthenticated anonymous client (simulates free tier with strict 20 req/day cap)
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        anon_bucket = f"anon_public:{today_str}"
        used = _USAGE_COUNTER.get(anon_bucket, 0)
        if used >= 30:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Public anonymous rate limit exceeded (30 req/day). Pass an X-API-Key header to unlock higher limits."
            )
        _USAGE_COUNTER[anon_bucket] = used + 1
        return {
            "tier": "free",
            "owner": "anonymous_public",
            "daily_limit": 30,
            "used_today": used + 1,
            "remaining": max(0, 30 - (used + 1))
        }

    keys = _load_keys()
    if key not in keys:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or unrecognized API key. Check X-API-Key header or create a key."
        )

    key_info = keys[key]
    key_tier = key_info.get("tier", "free")

    # Tier Authorization Gate
    if TIER_RANKS.get(key_tier, 0) < TIER_RANKS.get(min_tier, 1):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Endpoint requires minimum tier '{min_tier.upper()}'. Your current tier is '{key_tier.upper()}'. Upgrade your subscription."
        )

    # Rate Limiting Enforcement
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    bucket = f"{key}:{today_str}"
    used_today = _USAGE_COUNTER.get(bucket, 0)
    daily_limit = key_info.get("daily_limit", TIER_LIMITS.get(key_tier, 100))

    if used_today >= daily_limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded: You have reached your {daily_limit} requests/day limit for the '{key_tier}' tier."
        )

    _USAGE_COUNTER[bucket] = used_today + 1

    return {
        "api_key": key,
        "tier": key_tier,
        "owner": key_info.get("owner"),
        "daily_limit": daily_limit,
        "used_today": used_today + 1,
        "remaining": max(0, daily_limit - (used_today + 1))
    }


def get_key_quota_info(key: str) -> Optional[Dict[str, Any]]:
    """Returns current quota status for rate-limit response headers."""
    keys = _load_keys()
    if key not in keys:
        return None
    info = keys[key]
    tier = info.get("tier", "free")
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    bucket = f"{key}:{today_str}"
    used = _USAGE_COUNTER.get(bucket, 0)
    limit = info.get("daily_limit", TIER_LIMITS.get(tier, 100))
    return {
        "tier": tier,
        "daily_limit": limit,
        "used_today": used,
        "remaining": max(0, limit - used)
    }

