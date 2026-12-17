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
import threading
import contextlib
import urllib.parse
import requests
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple, Callable
from vault import get_db_connection

_DNS_PIN_LOCAL = threading.local()
_DNS_PATCH_LOCK = threading.Lock()
_DNS_PATCHED = False


def _ensure_dns_pin_hook() -> None:
    """Installs a thread-local DNS pin on urllib3 so TCP connects reuse the validated IP."""
    global _DNS_PATCHED
    if _DNS_PATCHED:
        return
    with _DNS_PATCH_LOCK:
        if _DNS_PATCHED:
            return
        try:
            import urllib3.util.connection as urllib3_conn
            orig_create = urllib3_conn.create_connection

            def _pinned_create_connection(address, *args, **kwargs):
                host, port = address
                pin_map = getattr(_DNS_PIN_LOCAL, "pins", None)
                if isinstance(pin_map, dict) and host:
                    pinned_ip = pin_map.get(str(host).strip().lower())
                    if pinned_ip:
                        return orig_create((pinned_ip, port), *args, **kwargs)
                return orig_create(address, *args, **kwargs)

            urllib3_conn.create_connection = _pinned_create_connection
        except Exception:
            pass
        _DNS_PATCHED = True


@contextlib.contextmanager
def _pinned_dns_context(host: str, resolved_ips: List[str]):
    if not host or not resolved_ips:
        yield
        return
    _ensure_dns_pin_hook()
    prev = getattr(_DNS_PIN_LOCAL, "pins", None)
    new_pins = dict(prev) if isinstance(prev, dict) else {}
    new_pins[host.lower()] = resolved_ips[0]
    _DNS_PIN_LOCAL.pins = new_pins
    try:
        yield
    finally:
        _DNS_PIN_LOCAL.pins = prev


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


def _is_disallowed_ip(ip_obj: ipaddress._BaseAddress, allow_private: bool = False) -> bool:
    """Blocks loopback, private, link-local, CGNAT (not is_global), multicast, reserved & IPv4-mapped internals."""
    mapped = getattr(ip_obj, "ipv4_mapped", None)
    if mapped is not None:
        return _is_disallowed_ip(mapped, allow_private=allow_private)
    if ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_reserved or ip_obj.is_unspecified:
        return True
    if not allow_private and (ip_obj.is_private or ip_obj.is_loopback or not ip_obj.is_global):
        return True
    return False


def resolve_and_validate_external_url(
    url: str,
    *,
    require_https: Optional[bool] = None,
    allow_private: bool = False,
    fail_closed_dns: Optional[bool] = None,
) -> Tuple[str, str, List[str]]:
    """
    Validates an external URL and returns (clean_url, hostname, validated_ips).
    Always blocks loopback/private/CGNAT/link-local/metadata/internal targets.
    """
    clean = str(url or "").strip()
    parsed = urllib.parse.urlparse(clean)
    is_prod = os.getenv("ENV", "dev").lower() == "production"
    must_https = is_prod if require_https is None else bool(require_https)
    strict_dns = is_prod if fail_closed_dns is None else bool(fail_closed_dns)

    if parsed.scheme not in ("https", "http") or parsed.username or parsed.password:
        raise ValueError("URL must use clean https:// (or http://) without embedded credentials.")
    if must_https and parsed.scheme != "https":
        raise ValueError("Production URLs require https://.")

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise ValueError("URL missing hostname.")
    if (
        host in ("169.254.169.254", "metadata.google.internal", "metadata.azure.internal", "localhost", "localhost.localdomain")
        or host.endswith((".internal", ".local", ".localhost", ".localdomain"))
    ):
        raise ValueError("Metadata and internal endpoints are not allowed.")

    resolved_ips: List[str] = []
    try:
        ip = ipaddress.ip_address(host)
        if _is_disallowed_ip(ip, allow_private=allow_private):
            raise ValueError("Private/internal IP addresses are not allowed.")
        resolved_ips = [str(ip)]
    except ValueError as ve:
        if "not allowed" in str(ve):
            raise
        try:
            infos = socket.getaddrinfo(host, None)
            seen = set()
            for info in infos:
                resolved_ip = info[4][0].split("%", 1)[0]
                ip_obj = ipaddress.ip_address(resolved_ip)
                if _is_disallowed_ip(ip_obj, allow_private=allow_private):
                    raise ValueError("Private/internal IP addresses are not allowed.")
                if resolved_ip not in seen:
                    seen.add(resolved_ip)
                    resolved_ips.append(resolved_ip)
        except ValueError as dns_ve:
            if "not allowed" in str(dns_ve):
                raise
        except socket.gaierror:
            if strict_dns:
                raise ValueError("External hostname could not be resolved.")
    return clean, host, resolved_ips


def validate_webhook_url(url: str) -> str:
    """Validates webhook target URL and blocks private/CGNAT/metadata SSRF targets."""
    clean, _host, _ips = resolve_and_validate_external_url(url, require_https=None, allow_private=False)
    return clean


def safe_http_request(
    requester: Callable[..., Any],
    url: str,
    *,
    max_redirects: int = 3,
    max_bytes: int = 8 * 1024 * 1024,
    require_https: bool = False,
    allow_private: bool = False,
    fail_closed_dns: bool = False,
    strip_sensitive_on_cross_origin: bool = True,
    **kwargs: Any,
):
    """
    Executes an outbound HTTP call via `requester` with:
    - Private/loopback/CGNAT/metadata SSRF validation on every hop
    - DNS pinning to validated IPs to stop DNS rebinding
    - Hop-by-hop redirect validation (`allow_redirects=False`)
    - Response byte cap enforcement
    """
    current_url = str(url or "").strip()
    orig_netloc = urllib.parse.urlparse(current_url).netloc.lower()
    req_kwargs = dict(kwargs)
    req_kwargs["allow_redirects"] = False
    if max_bytes and "stream" not in req_kwargs:
        req_kwargs["stream"] = True

    resp = None
    for _hop in range(max_redirects + 1):
        clean_url, host, ips = resolve_and_validate_external_url(
            current_url,
            require_https=require_https,
            allow_private=allow_private,
            fail_closed_dns=fail_closed_dns,
        )
        hop_kwargs = dict(req_kwargs)
        if _hop > 0 and strip_sensitive_on_cross_origin:
            cur_netloc = urllib.parse.urlparse(clean_url).netloc.lower()
            if cur_netloc != orig_netloc and isinstance(hop_kwargs.get("headers"), dict):
                hop_kwargs["headers"] = {
                    k: v for k, v in hop_kwargs["headers"].items()
                    if str(k).lower() not in ("authorization", "x-api-key", "cookie")
                }

        with _pinned_dns_context(host, ips):
            resp = requester(clean_url, **hop_kwargs)

        code = int(getattr(resp, "status_code", 0) or 0)
        loc = ""
        if 300 <= code < 400 and hasattr(resp, "headers") and resp.headers:
            loc = str(resp.headers.get("location") or resp.headers.get("Location") or "").strip()
        if loc and _hop < max_redirects:
            try:
                if hasattr(resp, "close"):
                    resp.close()
            except Exception:
                pass
            current_url = urllib.parse.urljoin(clean_url, loc)
            continue
        if max_bytes:
            existing_buf = getattr(resp, "_content", None)
            if isinstance(existing_buf, (bytes, bytearray)):
                if len(existing_buf) > max_bytes:
                    raise ValueError(f"Response exceeded {max_bytes} bytes limit.")
            elif callable(getattr(resp, "iter_content", None)):
                chunks = []
                total_len = 0
                try:
                    for chunk in resp.iter_content(chunk_size=65536):
                        if not chunk:
                            continue
                        total_len += len(chunk)
                        if total_len > max_bytes:
                            raise ValueError(f"Response exceeded {max_bytes} bytes limit.")
                        chunks.append(chunk)
                    if chunks:
                        resp._content = b"".join(chunks)
                except ValueError:
                    try:
                        if hasattr(resp, "close"):
                            resp.close()
                    except Exception:
                        pass
                    raise
                except Exception:
                    pass
            elif hasattr(resp, "content") and isinstance(resp.content, (bytes, bytearray)) and len(resp.content) > max_bytes:
                raise ValueError(f"Response exceeded {max_bytes} bytes limit.")
        return resp
    return resp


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
        sent_ok = False
        for attempt in range(2):
            try:
                res = safe_http_request(
                    requests.post,
                    hook["url"],
                    max_redirects=0,
                    require_https=(os.getenv("ENV", "dev").lower() == "production"),
                    fail_closed_dns=(os.getenv("ENV", "dev").lower() == "production"),
                    data=body_bytes,
                    headers={
                        "Content-Type": "application/json",
                        "X-ExtrovertNerd-Signature": sig_header
                    },
                    timeout=8,
                )
                if 200 <= res.status_code < 300:
                    delivered += 1
                    sent_ok = True
                    break
                if res.status_code in (429, 500, 502, 503, 504) and attempt == 0:
                    time.sleep(0.5)
                    continue
                print(f"[-] Webhook delivery HTTP {res.status_code} ({hook['url']})")
                break
            except Exception as wh_err:
                if attempt == 0:
                    time.sleep(0.5)
                    continue
                print(f"[-] Webhook delivery error ({hook['url']}): {wh_err}")
        if not sent_ok:
            failed += 1

    return {"delivered": delivered, "failed": failed}
