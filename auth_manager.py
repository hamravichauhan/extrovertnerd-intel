import os
import json
import time
import hmac
import hashlib
import secrets
import threading
from datetime import datetime, timezone
from typing import Dict, Any, Optional, Tuple, List
from fastapi import Header, Query, HTTPException, Request, status
from config import DATA_DIR
from vault import get_db_connection

KEYS_FILE = os.path.join(DATA_DIR, "api_keys.json")
_KEYS_LOCK = threading.Lock()

# Legacy hardcoded starter keys explicitly forbidden & purged on migration
REMOVED_DEFAULT_KEYS = frozenset({
    "agy_free_dev_001",
    "agy_pro_live_778",
    "agy_ent_vip_990",
    "agy_admin_master_secret",
})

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

_FAILED_AUTH_LOCK = threading.Lock()
_FAILED_AUTH_HITS: Dict[str, List[float]] = {}
_FAILED_AUTH_MAX = 20
_FAILED_AUTH_WINDOW_S = 300


def hash_api_key(raw_key: str) -> str:
    """Returns canonical SHA-256 hex digest for an API key."""
    return hashlib.sha256(str(raw_key or "").encode("utf-8")).hexdigest()


def _removed_default_hashes() -> frozenset:
    return frozenset(hash_api_key(k) for k in REMOVED_DEFAULT_KEYS)


_USAGE_TABLE_LOCK = threading.Lock()
_USAGE_TABLE_INIT_PATH: Optional[str] = None


def _get_keys_file() -> str:
    return KEYS_FILE


def _init_usage_table():
    global _USAGE_TABLE_INIT_PATH
    import vault as _v
    cur_db = _v.DB_PATH
    if _USAGE_TABLE_INIT_PATH == cur_db and os.path.exists(cur_db):
        return
    with _USAGE_TABLE_LOCK:
        if _USAGE_TABLE_INIT_PATH == cur_db and os.path.exists(cur_db):
            return
        conn = get_db_connection()
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS api_key_usage (
                    api_key TEXT NOT NULL,
                    usage_date TEXT NOT NULL,
                    count INTEGER DEFAULT 0,
                    PRIMARY KEY (api_key, usage_date)
                );
            """)
            conn.commit()
            _USAGE_TABLE_INIT_PATH = cur_db
        finally:
            conn.close()


def _get_daily_usage(usage_key: str, usage_date: str) -> int:
    _init_usage_table()
    conn = get_db_connection()
    try:
        row = conn.execute(
            "SELECT count FROM api_key_usage WHERE api_key = ? AND usage_date = ?",
            (usage_key, usage_date)
        ).fetchone()
        return int(row[0]) if row else 0
    finally:
        conn.close()


def _increment_daily_usage(usage_key: str, usage_date: str) -> int:
    _init_usage_table()
    conn = get_db_connection()
    try:
        conn.execute("""
            INSERT INTO api_key_usage (api_key, usage_date, count)
            VALUES (?, ?, 1)
            ON CONFLICT(api_key, usage_date) DO UPDATE SET count = count + 1
        """, (usage_key, usage_date))
        conn.commit()
        row = conn.execute(
            "SELECT count FROM api_key_usage WHERE api_key = ? AND usage_date = ?",
            (usage_key, usage_date)
        ).fetchone()
        return int(row[0]) if row else 1
    finally:
        conn.close()


def _consume_daily_usage(usage_key: str, usage_date: str, limit: int) -> Tuple[bool, int]:
    """Atomically checks quota and increments daily usage in one SQLite round-trip."""
    if limit <= 0:
        return False, 0
    _init_usage_table()
    conn = get_db_connection()
    try:
        cur = conn.execute("""
            INSERT INTO api_key_usage (api_key, usage_date, count)
            VALUES (?, ?, 1)
            ON CONFLICT(api_key, usage_date) DO UPDATE SET count = api_key_usage.count + 1
            WHERE api_key_usage.count < ?
        """, (usage_key, usage_date, int(limit)))
        conn.commit()
        allowed = (cur.rowcount or 0) == 1
        row = conn.execute(
            "SELECT count FROM api_key_usage WHERE api_key = ? AND usage_date = ?",
            (usage_key, usage_date)
        ).fetchone()
        used = int(row[0]) if row else 0
        return allowed, used
    finally:
        conn.close()


def migrate_key_store_dict(raw_data: Any) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Converts legacy plaintext {raw_key: meta} store into version-2 hashed store:
      {"version": 2, "keys": {sha256_hex: {key_hash, key_prefix, tier, owner, ...}}}
    Automatically strips legacy hardcoded default dev/admin keys.
    """
    dev_hashes = _removed_default_hashes()
    if isinstance(raw_data, dict) and raw_data.get("version") == 2 and isinstance(raw_data.get("keys"), dict):
        cleaned: Dict[str, Dict[str, Any]] = {}
        removed_dev = 0
        for kh, meta in raw_data["keys"].items():
            if not isinstance(meta, dict):
                continue
            khash = str(meta.get("key_hash") or kh).strip().lower()
            if khash in dev_hashes:
                removed_dev += 1
                continue
            entry = dict(meta)
            entry["key_hash"] = khash
            entry.setdefault("key_prefix", khash[:12])
            entry.setdefault("revoked", False)
            entry.setdefault("revoked_at", None)
            entry.setdefault("revoked_reason", None)
            cleaned[khash] = entry
        return {"version": 2, "keys": cleaned}, {
            "already_v2": True,
            "migrated_keys": 0,
            "removed_dev_keys": removed_dev,
            "total_keys": len(cleaned),
        }

    new_keys: Dict[str, Dict[str, Any]] = {}
    migrated = 0
    removed_dev = 0
    if isinstance(raw_data, dict):
        for raw_key, meta in raw_data.items():
            if not isinstance(meta, dict) or not raw_key:
                continue
            raw_str = str(raw_key).strip()
            if raw_str in REMOVED_DEFAULT_KEYS:
                removed_dev += 1
                continue
            # Support re-hashing only if not already a 64-char sha256 hex digest with key_hash match
            is_prehashed = (
                len(raw_str) == 64
                and all(ch in "0123456789abcdef" for ch in raw_str.lower())
                and str(meta.get("key_hash") or "").lower() == raw_str.lower()
            )
            khash = raw_str.lower() if is_prehashed else hash_api_key(raw_str)
            if khash in dev_hashes:
                removed_dev += 1
                continue
            tier_clean = str(meta.get("tier") or "free").lower()
            new_keys[khash] = {
                "key_hash": khash,
                "key_prefix": str(meta.get("key_prefix") or (raw_str[:16] if not is_prehashed else khash[:12])),
                "tier": tier_clean,
                "owner": str(meta.get("owner") or ""),
                "created_at": meta.get("created_at") or datetime.now(timezone.utc).isoformat(),
                "daily_limit": int(meta.get("daily_limit") or TIER_LIMITS.get(tier_clean, 100)),
                "revoked": bool(meta.get("revoked", False)),
                "revoked_at": meta.get("revoked_at"),
                "revoked_reason": meta.get("revoked_reason"),
            }
            migrated += 1

    return {"version": 2, "keys": new_keys}, {
        "already_v2": False,
        "migrated_keys": migrated,
        "removed_dev_keys": removed_dev,
        "total_keys": len(new_keys),
    }


def _save_key_store(store: Dict[str, Any]) -> None:
    """Safely writes v2 hashed API key store with owner-only (0600) permissions."""
    keys_file = _get_keys_file()
    os.makedirs(os.path.dirname(keys_file) or DATA_DIR, exist_ok=True)
    tmp_path = f"{keys_file}.tmp"
    with _KEYS_LOCK:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(store, f, indent=2)
        os.replace(tmp_path, keys_file)
        try:
            os.chmod(keys_file, 0o600)
        except OSError:
            pass


def _load_key_store() -> Dict[str, Any]:
    """Loads hashed v2 API keys from disk; never seeds hardcoded default dev/admin keys."""
    keys_file = _get_keys_file()
    if not os.path.exists(keys_file):
        return {"version": 2, "keys": {}}

    try:
        with open(keys_file, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except Exception:
        return {"version": 2, "keys": {}}

    store, summary = migrate_key_store_dict(raw)
    auto_migrate = os.getenv("AUTO_MIGRATE_API_KEYS", "true").strip().lower() in ("true", "1", "yes")
    if auto_migrate and (not summary["already_v2"] or summary["removed_dev_keys"] > 0):
        _save_key_store(store)
    return store


def _lookup_key_record(raw_key: str) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    """
    Performs constant-time lookup against ADMIN_API_KEY env var and hashed v2 key store.
    Returns (usage_key_hash, metadata_dict) or (None, None).
    """
    clean_key = str(raw_key or "").strip()
    if not clean_key:
        return None, None

    env_admin = os.getenv("ADMIN_API_KEY", "").strip()
    if env_admin and hmac.compare_digest(clean_key, env_admin):
        khash = hash_api_key(clean_key)
        return khash, {
            "key_hash": khash,
            "key_prefix": "env_admin",
            "tier": "admin",
            "owner": "env_admin@extrovertnerd.io",
            "daily_limit": TIER_LIMITS["admin"],
            "revoked": False,
        }

    if clean_key in REMOVED_DEFAULT_KEYS:
        return None, None

    store = _load_key_store()
    req_hash = hash_api_key(clean_key)
    matched_hash: Optional[str] = None
    matched_meta: Optional[Dict[str, Any]] = None
    for stored_hash, meta in (store.get("keys") or {}).items():
        if hmac.compare_digest(str(stored_hash), req_hash):
            matched_hash = str(stored_hash)
            matched_meta = meta
    if matched_meta is not None:
        return matched_hash, matched_meta
    return None, None


def is_admin_configured() -> bool:
    """Returns True if ADMIN_API_KEY env var or an active hashed admin key exists."""
    if os.getenv("ADMIN_API_KEY", "").strip():
        return True
    store = _load_key_store()
    return any(
        meta.get("tier") == "admin" and not meta.get("revoked", False)
        for meta in (store.get("keys") or {}).values()
    )


def generate_new_api_key(tier: str = "free", owner: str = "new_user@example.com") -> Dict[str, Any]:
    """Generates a cryptographically random API key, persists ONLY its SHA-256 hash, and returns raw token once."""
    tier_clean = tier.lower().strip()
    if tier_clean not in TIER_LIMITS:
        raise ValueError(f"Invalid tier '{tier}'. Must be one of: {list(TIER_LIMITS.keys())}")

    prefix_tag = f"agy_{tier_clean}_"
    token = prefix_tag + secrets.token_hex(24)
    khash = hash_api_key(token)
    now_iso = datetime.now(timezone.utc).isoformat()

    store = _load_key_store()
    store["keys"][khash] = {
        "key_hash": khash,
        "key_prefix": token[:16],
        "tier": tier_clean,
        "owner": str(owner).strip(),
        "created_at": now_iso,
        "daily_limit": TIER_LIMITS[tier_clean],
        "revoked": False,
        "revoked_at": None,
        "revoked_reason": None,
    }
    _save_key_store(store)

    return {
        "api_key": token,
        "key_hash": khash,
        "key_prefix": token[:16],
        "tier": tier_clean,
        "owner": str(owner).strip(),
        "daily_limit": TIER_LIMITS[tier_clean],
    }


def revoke_api_key(identifier: str, reason: str = "admin_revoked") -> Optional[Dict[str, Any]]:
    """Revokes an API key by raw token, full SHA-256 hash, or unique key_prefix."""
    ident = str(identifier or "").strip()
    if not ident:
        return None
    ident_hash = ident.lower() if (len(ident) == 64 and all(c in "0123456789abcdef" for c in ident.lower())) else hash_api_key(ident)

    store = _load_key_store()
    keys_map = store.get("keys") or {}
    target_hash: Optional[str] = None
    for kh, meta in keys_map.items():
        if hmac.compare_digest(str(kh), ident_hash):
            target_hash = kh
            break
    if target_hash is None:
        prefix_matches = [kh for kh, meta in keys_map.items() if str(meta.get("key_prefix") or "") == ident]
        if len(prefix_matches) == 1:
            target_hash = prefix_matches[0]

    if target_hash is None:
        return None

    now_iso = datetime.now(timezone.utc).isoformat()
    meta = keys_map[target_hash]
    meta["revoked"] = True
    meta["revoked_at"] = now_iso
    meta["revoked_reason"] = str(reason or "admin_revoked")[:120]
    _save_key_store(store)
    return dict(meta)


def revoke_keys_by_owner(owner: str, reason: str = "subscription_revoked") -> int:
    """Revokes all active API keys belonging to `owner` (used on subscription cancel/refund/dispute/rotation)."""
    clean_owner = str(owner or "").strip().lower()
    if not clean_owner or clean_owner == "anonymous_public":
        return 0
    store = _load_key_store()
    keys_map = store.get("keys") or {}
    now_iso = datetime.now(timezone.utc).isoformat()
    count = 0
    for meta in keys_map.values():
        if str(meta.get("owner") or "").strip().lower() == clean_owner and not meta.get("revoked", False):
            meta["revoked"] = True
            meta["revoked_at"] = now_iso
            meta["revoked_reason"] = str(reason or "subscription_revoked")[:120]
            count += 1
    if count:
        _save_key_store(store)
    return count


def list_api_keys(include_revoked: bool = True) -> List[Dict[str, Any]]:
    """Lists hashed API key metadata (never plaintext tokens)."""
    store = _load_key_store()
    out: List[Dict[str, Any]] = []
    for meta in (store.get("keys") or {}).values():
        if not include_revoked and meta.get("revoked"):
            continue
        out.append({
            "key_hash": meta.get("key_hash"),
            "key_prefix": meta.get("key_prefix"),
            "tier": meta.get("tier"),
            "owner": meta.get("owner"),
            "created_at": meta.get("created_at"),
            "daily_limit": meta.get("daily_limit"),
            "revoked": bool(meta.get("revoked", False)),
            "revoked_at": meta.get("revoked_at"),
            "revoked_reason": meta.get("revoked_reason"),
        })
    return out


def get_or_create_user_api_key(owner: str, tier: str = "pro", rotate: bool = False) -> Dict[str, Any]:
    """
    Creates a new personal hashed API key or rotates existing keys for `owner`.
    Plaintext keys cannot be recovered after creation; non-rotated calls return metadata unless first mint.
    """
    clean_owner = owner.strip().lower()
    store = _load_key_store()
    if not rotate:
        for meta in (store.get("keys") or {}).values():
            if (
                str(meta.get("owner", "")).strip().lower() == clean_owner
                and meta.get("tier") == tier
                and not meta.get("revoked", False)
            ):
                return {
                    "api_key": None,
                    "already_provisioned": True,
                    "key_prefix": meta.get("key_prefix"),
                    "tier": tier,
                    "owner": clean_owner,
                    "daily_limit": meta.get("daily_limit", TIER_LIMITS.get(tier, 10000)),
                    "message": "Personal API key already exists (stored hashed). Pass rotate=true to replace it.",
                }
    else:
        revoke_keys_by_owner(clean_owner, reason="rotated")
    return generate_new_api_key(tier=tier, owner=clean_owner)


def _is_trusted_proxy_peer(peer_host: str) -> bool:
    if not peer_host:
        return False
    extra = {x.strip() for x in os.getenv("TRUSTED_PROXY_IPS", "").split(",") if x.strip()}
    if peer_host in extra:
        return True
    try:
        import ipaddress
        ip_obj = ipaddress.ip_address(peer_host.split("%", 1)[0])
        return bool(ip_obj.is_loopback or ip_obj.is_private)
    except ValueError:
        return peer_host in ("testclient", "localhost")


def _get_anon_client_ip(request: Optional[Request]) -> str:
    """Extracts client IP without trusting X-Forwarded-For unless peer is a trusted loopback/private proxy."""
    if request is None:
        return "local"
    peer_host = request.client.host if request.client else "unknown"
    trust_proxy = (
        os.getenv("TRUSTED_PROXY", "").lower() in ("true", "1")
        or os.getenv("ENV", "dev").lower() == "production"
    )
    if trust_proxy and _is_trusted_proxy_peer(peer_host):
        xff_raw = (request.headers.get("x-forwarded-for") or "").strip()
        if xff_raw:
            parts = [p.strip() for p in xff_raw.split(",") if p.strip()]
            if parts:
                return parts[-1][:64]
        xri = (request.headers.get("x-real-ip") or "").strip()
        if xri:
            return xri[:64]
    return peer_host


def _check_and_record_failed_auth(client_ip: str, record_failure: bool = False) -> None:
    now = time.time()
    with _FAILED_AUTH_LOCK:
        if len(_FAILED_AUTH_HITS) > 512:
            stale = [ip for ip, ts in _FAILED_AUTH_HITS.items() if not ts or (now - ts[-1]) > _FAILED_AUTH_WINDOW_S]
            for ip in stale:
                _FAILED_AUTH_HITS.pop(ip, None)
        hits = [t for t in _FAILED_AUTH_HITS.get(client_ip, []) if now - t < _FAILED_AUTH_WINDOW_S]
        if len(hits) >= _FAILED_AUTH_MAX:
            _FAILED_AUTH_HITS[client_ip] = hits
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many failed authentication attempts. Wait before retrying.",
            )
        if record_failure:
            hits.append(now)
            _FAILED_AUTH_HITS[client_ip] = hits


def reset_failed_auth_cache() -> None:
    """Test helper to clear failed auth brute-force counters."""
    with _FAILED_AUTH_LOCK:
        _FAILED_AUTH_HITS.clear()


def authenticate_api_key(
    request: Request,
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    api_key_query: Optional[str] = Query(None, alias="api_key"),
    min_tier: str = "free"
) -> Dict[str, Any]:
    """
    FastAPI dependency that enforces SHA-256 hashed API key authentication, revocation checks,
    tier gating, brute-force protection, and rolling daily rate limit quotas.
    """
    key = (x_api_key or api_key_query or "").strip()
    client_ip = _get_anon_client_ip(request)

    if not key:
        anon_limit = int(os.getenv("ANON_DAILY_LIMIT", "200"))
        anon_bucket = f"anon:{client_ip}"
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        allowed, new_used = _consume_daily_usage(anon_bucket, today_str, anon_limit)
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Public anonymous rate limit exceeded ({anon_limit} req/day per IP). Pass an X-API-Key header to unlock higher limits."
            )
        return {
            "tier": "free",
            "owner": "anonymous_public",
            "daily_limit": anon_limit,
            "used_today": new_used,
            "remaining": max(0, anon_limit - new_used)
        }

    _check_and_record_failed_auth(client_ip, record_failure=False)
    key_hash, key_info = _lookup_key_record(key)
    if not key_hash or not key_info:
        _check_and_record_failed_auth(client_ip, record_failure=True)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or unrecognized API key. Check X-API-Key header or create a key."
        )

    if key_info.get("revoked"):
        _check_and_record_failed_auth(client_ip, record_failure=True)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key has been revoked."
        )

    key_tier = key_info.get("tier", "free")
    if TIER_RANKS.get(key_tier, 0) < TIER_RANKS.get(min_tier, 1):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Endpoint requires minimum tier '{min_tier.upper()}'. Your current tier is '{key_tier.upper()}'. Upgrade your subscription."
        )

    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    daily_limit = key_info.get("daily_limit", TIER_LIMITS.get(key_tier, 100))
    allowed, new_used = _consume_daily_usage(key_hash, today_str, daily_limit)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded: You have reached your {daily_limit} requests/day limit for the '{key_tier}' tier."
        )
    return {
        "key_hash": key_hash,
        "key_prefix": key_info.get("key_prefix", ""),
        "tier": key_tier,
        "owner": key_info.get("owner"),
        "daily_limit": daily_limit,
        "used_today": new_used,
        "remaining": max(0, daily_limit - new_used)
    }


def get_key_quota_info(key: str, client_ip: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Returns current quota status for rate-limit headers; optionally enforces IP brute-force lockout."""
    clean_key = (key or "").strip()
    if client_ip:
        _check_and_record_failed_auth(client_ip, record_failure=False)
    key_hash, info = _lookup_key_record(clean_key)
    if not key_hash or not info or info.get("revoked"):
        if client_ip and clean_key:
            _check_and_record_failed_auth(client_ip, record_failure=True)
        return None
    tier = info.get("tier", "free")
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    used = _get_daily_usage(key_hash, today_str)
    limit = info.get("daily_limit", TIER_LIMITS.get(tier, 100))
    return {
        "key_hash": key_hash,
        "owner": info.get("owner", ""),
        "tier": tier,
        "daily_limit": limit,
        "used_today": used,
        "remaining": max(0, limit - used)
    }
