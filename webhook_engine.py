"""
ExtrovertNerd Outbound Developer Webhook Engine
Allows Pro/Enterprise developers and AI agents to subscribe to real-time
push events (high-signal stories, funding rounds, CVE advisories) signed with
HMAC-SHA256 (X-ExtrovertNerd-Signature).
STRICT DESIGN: Zero emojis, 100% ExtrovertNerd branded.
"""

import os
import hmac
import time
import json
import socket
import hashlib
import secrets
import ipaddress
import urllib.parse
import requests
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional
from vault import get_db_connection


def init_webhooks_table():
    """Initializes developer_webhooks table in tech_vault.db."""
    conn = get_db_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS developer_webhooks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner TEXT NOT NULL,
            url TEXT NOT NULL,
            secret TEXT NOT NULL,
            event_filter TEXT DEFAULT 'ALL',
            min_score INTEGER DEFAULT 75,
            active INTEGER DEFAULT 1,
            created_at TEXT NOT NULL
        );
    """)
    conn.commit()
    conn.close()


def _is_disallowed_ip(ip_obj: ipaddress._BaseAddress, is_prod: bool) -> bool:
    if ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_reserved or ip_obj.is_unspecified:
        return True
    if is_prod and (ip_obj.is_private or ip_obj.is_loopback):
        return True
    return False


def validate_webhook_url(url: str) -> str:
    """Validates webhook target URL and blocks private/metadata SSRF targets and DNS-rebound hosts."""
    clean = str(url or "").strip()
    parsed = urllib.parse.urlparse(clean)
    is_prod = os.getenv("ENV", "dev").lower() == "production"
    if parsed.scheme not in ("https", "http"):
        raise ValueError("Webhook URL must use https:// (or http:// in dev).")
    if is_prod and parsed.scheme != "https":
        raise ValueError("Production webhooks require https://.")

    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("Webhook URL missing hostname.")
    if host in ("169.254.169.254", "metadata.google.internal", "metadata.azure.internal") or host.endswith((".internal", ".local")):
        raise ValueError("Metadata and internal endpoints are not allowed.")
    if is_prod and host in ("localhost", "localhost.localdomain"):
        raise ValueError("Private/internal IP addresses are not allowed for webhooks.")

    try:
        ip = ipaddress.ip_address(host)
        if _is_disallowed_ip(ip, is_prod):
            raise ValueError("Private/internal IP addresses are not allowed for webhooks.")
    except ValueError as ve:
        if "not allowed" in str(ve):
            raise
        # Hostname provided: resolve DNS and block disallowed IPs
        try:
            infos = socket.getaddrinfo(host, None)
            for info in infos:
                resolved_ip = info[4][0]
                ip_obj = ipaddress.ip_address(resolved_ip)
                if _is_disallowed_ip(ip_obj, is_prod):
                    raise ValueError("Private/internal IP addresses are not allowed for webhooks.")
        except ValueError as dns_ve:
            if "not allowed" in str(dns_ve):
                raise
        except socket.gaierror:
            if is_prod:
                raise ValueError("Webhook hostname could not be resolved.")
    return clean


def register_webhook(
    owner: str,
    url: str,
    event_filter: str = "ALL",
    min_score: int = 75
) -> Dict[str, Any]:
    init_webhooks_table()
    valid_url = validate_webhook_url(url)
    secret = "whsec_" + secrets.token_hex(24)
    now_iso = datetime.now(timezone.utc).isoformat()
    clean_filter = event_filter.strip().upper() or "ALL"
    score_val = max(0, min(100, int(min_score)))

    conn = get_db_connection()
    cur = conn.execute("""
        INSERT INTO developer_webhooks (owner, url, secret, event_filter, min_score, active, created_at)
        VALUES (?, ?, ?, ?, ?, 1, ?)
    """, (owner, valid_url, secret, clean_filter, score_val, now_iso))
    wh_id = cur.lastrowid
    conn.commit()
    conn.close()

    return {
        "id": wh_id,
        "owner": owner,
        "url": valid_url,
        "secret": secret,
        "event_filter": clean_filter,
        "min_score": score_val,
        "active": True,
        "created_at": now_iso
    }


def list_webhooks(owner: str) -> List[Dict[str, Any]]:
    init_webhooks_table()
    conn = get_db_connection()
    rows = conn.execute(
        "SELECT id, owner, url, event_filter, min_score, active, created_at FROM developer_webhooks WHERE owner = ? ORDER BY id DESC",
        (owner,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def delete_webhook(owner: str, webhook_id: int) -> bool:
    init_webhooks_table()
    conn = get_db_connection()
    cur = conn.execute("DELETE FROM developer_webhooks WHERE id = ? AND owner = ?", (webhook_id, owner))
    deleted = cur.rowcount > 0
    conn.commit()
    conn.close()
    return deleted


def sign_webhook_payload(payload_bytes: bytes, secret: str, timestamp: Optional[int] = None) -> str:
    ts = timestamp or int(time.time())
    signed_msg = f"{ts}.".encode("utf-8") + payload_bytes
    sig = hmac.new(secret.encode("utf-8"), signed_msg, hashlib.sha256).hexdigest()
    return f"t={ts},v1={sig}"


def _story_matches_filter(story: Dict[str, Any], event_filter: str, min_score: int) -> bool:
    if int(story.get("virality_score", 0)) < min_score:
        return False
    if event_filter == "ALL":
        return True
    cat = str(story.get("category", "")).upper()
    metrics_str = json.dumps(story.get("metrics") or []).upper()
    if event_filter == "SECURITY":
        return "SECURITY" in cat or "CVE-" in metrics_str or "CVSS" in metrics_str
    if event_filter == "FUNDING":
        return "VENTURE" in cat or "STARTUP" in cat or "$" in metrics_str
    return event_filter in cat


def dispatch_webhooks_for_stories(stories: List[Dict[str, Any]]) -> Dict[str, int]:
    """Delivers HMAC-signed story events to matching active developer webhooks."""
    init_webhooks_table()
    if not stories:
        return {"delivered": 0, "failed": 0}

    conn = get_db_connection()
    hooks = [dict(r) for r in conn.execute("SELECT * FROM developer_webhooks WHERE active = 1").fetchall()]
    conn.close()

    delivered = 0
    failed = 0
    for hook in hooks:
        matching = [s for s in stories if _story_matches_filter(s, hook["event_filter"], hook["min_score"])]
        if not matching:
            continue
        body_bytes = json.dumps({
            "event": "extrovertnerd.signals.batch",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "count": len(matching[:10]),
            "stories": matching[:10]
        }, default=str).encode("utf-8")
        sig_header = sign_webhook_payload(body_bytes, hook["secret"])
        try:
            validate_webhook_url(hook["url"])
            res = requests.post(
                hook["url"],
                data=body_bytes,
                headers={
                    "Content-Type": "application/json",
                    "X-ExtrovertNerd-Signature": sig_header
                },
                timeout=8,
                allow_redirects=False
            )
            if 200 <= res.status_code < 300:
                delivered += 1
            else:
                failed += 1
        except Exception:
            failed += 1

    return {"delivered": delivered, "failed": failed}
