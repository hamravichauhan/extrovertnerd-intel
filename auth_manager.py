import os
import json
import time
import secrets
import threading
from datetime import datetime, timezone
from typing import Dict, Any, Optional
from fastapi import Header, Query, HTTPException, Request, status
from config import DATA_DIR
from vault import get_db_connection

KEYS_FILE = os.path.join(DATA_DIR, "api_keys.json")
_KEYS_LOCK = threading.Lock()

# Default Tier Limits (Daily Request Quotas)
TIER_LIMITS = {
    "free": 100,            # 100 requests per day (Community / Hobbyist)
    "pro": 10000,           # 10,000 requests per day ($29/mo Pro Tier)
    "ultra": 25000,         # 25,000 requests per day ($79/mo Ultra Tier)
    "enterprise": 1000000,  # 1M requests per day (Institutional / B2B)
    "admin": 1000000        # Unlimited Admin access
}

TIER_RANKS = {
    "free": 1,
    "pro": 2,
    "ultra": 3,
    "enterprise": 4,
    "admin": 5
}


def _init_usage_table():
    conn = get_db_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS api_key_usage (
            api_key TEXT NOT NULL,
            usage_date TEXT NOT NULL,
            count INTEGER DEFAULT 0,
            PRIMARY KEY (api_key, usage_date)
        );
    """)
    conn.commit()
    conn.close()


def _get_daily_usage(api_key: str, usage_date: str) -> int:
    _init_usage_table()
    conn = get_db_connection()
    row = conn.execute(
        "SELECT count FROM api_key_usage WHERE api_key = ? AND usage_date = ?",
        (api_key, usage_date)
    ).fetchone()
    conn.close()
    return int(row[0]) if row else 0


def _increment_daily_usage(api_key: str, usage_date: str) -> int:
    _init_usage_table()
    conn = get_db_connection()
    conn.execute("""
        INSERT INTO api_key_usage (api_key, usage_date, count)
        VALUES (?, ?, 1)
        ON CONFLICT(api_key, usage_date) DO UPDATE SET count = count + 1
    """, (api_key, usage_date))
    conn.commit()
    row = conn.execute(
        "SELECT count FROM api_key_usage WHERE api_key = ? AND usage_date = ?",
        (api_key, usage_date)
    ).fetchone()
    conn.close()
    return int(row[0]) if row else 1


def _load_keys() -> Dict[str, Dict[str, Any]]:
    """Loads existing API keys or initializes with pre-configured developer test keys."""
    if os.path.exists(KEYS_FILE):
        try:
            with open(KEYS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass

    if os.getenv("ENV", "dev").lower() == "production" and os.getenv("SEED_DEV_KEYS", "false").lower() != "true":
        admin_key = os.getenv("ADMIN_API_KEY", "").strip() or ("agy_admin_" + secrets.token_hex(24))
        prod_keys = {
            admin_key: {
                "tier": "admin",
                "owner": "system_admin@extrovertnerd.io",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "daily_limit": TIER_LIMITS["admin"]
            }
        }
        _save_keys(prod_keys)
        return prod_keys

    # Default starter keys for dev/test operation only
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
    """Safely writes API keys to data/api_keys.json with owner-only permissions."""
    os.makedirs(DATA_DIR, exist_ok=True)
    with _KEYS_LOCK:
        with open(KEYS_FILE, "w", encoding="utf-8") as f:
            json.dump(keys_data, f, indent=2)
        try:
            os.chmod(KEYS_FILE, 0o600)
        except OSError:
            pass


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


def get_or_create_user_api_key(owner: str, tier: str = "pro", rotate: bool = False) -> Dict[str, Any]:
    """Retrieves an existing API key for an owner or generates/rotates a new one."""
    clean_owner = owner.strip().lower()
    keys = _load_keys()
    if not rotate:
        for token, info in keys.items():
            if str(info.get("owner", "")).strip().lower() == clean_owner and info.get("tier") == tier:
                return {
                    "api_key": token,
                    "tier": tier,
                    "owner": clean_owner,
                    "daily_limit": info.get("daily_limit", TIER_LIMITS.get(tier, 10000))
                }
    else:
        keys = {k: v for k, v in keys.items() if str(v.get("owner", "")).strip().lower() != clean_owner}
        _save_keys(keys)
    return generate_new_api_key(tier=tier, owner=clean_owner)


def _get_anon_client_ip(request: Optional[Request]) -> str:
    """Extracts client IP without trusting leftmost client-spoofable X-Forwarded-For entries."""
    if request is None:
        return "local"
    trust_proxy = (
        os.getenv("TRUSTED_PROXY", "").lower() in ("true", "1")
        or os.getenv("ENV", "dev").lower() == "production"
    )
    if trust_proxy:
        xff_raw = (request.headers.get("x-forwarded-for") or "").strip()
        if xff_raw:
            parts = [p.strip() for p in xff_raw.split(",") if p.strip()]
            if parts:
                return parts[-1][:64]
        xri = (request.headers.get("x-real-ip") or "").strip()
        if xri:
            return xri[:64]
    return request.client.host if request.client else "unknown"


def authenticate_api_key(
    request: Request,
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

    # Allow public unauthenticated access with per-IP daily quota (not shared globally)
    if not key:
        anon_limit = int(os.getenv("ANON_DAILY_LIMIT", "200"))
        client_ip = _get_anon_client_ip(request)
        anon_bucket = f"anon:{client_ip}"
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        used = _get_daily_usage(anon_bucket, today_str)
        if used >= anon_limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Public anonymous rate limit exceeded ({anon_limit} req/day per IP). Pass an X-API-Key header to unlock higher limits."
            )
        new_used = _increment_daily_usage(anon_bucket, today_str)
        return {
            "tier": "free",
            "owner": "anonymous_public",
            "daily_limit": anon_limit,
            "used_today": new_used,
            "remaining": max(0, anon_limit - new_used)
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
    used_today = _get_daily_usage(key, today_str)
    daily_limit = key_info.get("daily_limit", TIER_LIMITS.get(key_tier, 100))

    if used_today >= daily_limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded: You have reached your {daily_limit} requests/day limit for the '{key_tier}' tier."
        )

    new_used = _increment_daily_usage(key, today_str)

    return {
        "api_key": key,
        "tier": key_tier,
        "owner": key_info.get("owner"),
        "daily_limit": daily_limit,
        "used_today": new_used,
        "remaining": max(0, daily_limit - new_used)
    }


def get_key_quota_info(key: str) -> Optional[Dict[str, Any]]:
    """Returns current quota status for rate-limit response headers."""
    keys = _load_keys()
    if key not in keys:
        return None
    info = keys[key]
    tier = info.get("tier", "free")
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    used = _get_daily_usage(key, today_str)
    limit = info.get("daily_limit", TIER_LIMITS.get(tier, 100))
    return {
        "tier": tier,
        "daily_limit": limit,
        "used_today": used,
        "remaining": max(0, limit - used)
    }

