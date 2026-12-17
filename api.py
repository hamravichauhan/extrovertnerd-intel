import os
import re
import io
import csv
import html as html_lib
import hmac
import time
import zlib
import json
import base64
import hashlib
import secrets
import sqlite3
import urllib.parse
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
import requests
import stripe
from fastapi import FastAPI, Query, HTTPException, Depends, Header, BackgroundTasks, Request, Response, status
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse, RedirectResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool
from config import DATA_DIR
from vault import (
    DB_PATH as VAULT_DB_PATH,
    init_vault,
    get_db_connection,
    get_vault_stats,
    list_recent_arcs,
    get_story_arc,
    get_categorized_digest,
    search_stories_fts
)
from velocity import compute_trend_velocity, get_pre_viral_alerts
from auth_manager import (
    authenticate_api_key,
    generate_new_api_key,
    revoke_api_key,
    list_api_keys,
    is_admin_configured,
    get_key_quota_info,
    get_or_create_user_api_key
)
from platforms.telegram_pro.pdf_dossier_generator import generate_story_pdf_dossier, DOSSIER_DIR
from platforms.telegram_pro.pro_reports_pdf import (
    generate_battlecard_pdf,
    generate_dealflow_pdf,
    generate_security_brief_pdf,
    generate_executive_digest_pdf,
)
from platforms.telegram_pro.subscription_engine import (
    init_subscription_db,
    activate_stripe_subscription,
    deactivate_stripe_subscription,
    revoke_stripe_subscription,
    record_stripe_event_if_new,
    LINK_CODE_TTL_SECONDS,
    get_user_subscription,
    get_subscription_by_email_or_customer,
    provision_vip_telegram_access,
    derive_web_user_id,
    generate_telegram_link_code
)
from platforms.telegram_pro.threshold_pager import get_user_pager_filters, init_pager_db
from agency_engine import (
    init_agency_tables,
    create_or_update_workspace,
    list_workspaces,
    list_pending_approvals,
    review_approval_item
)
from alpha_tracker import init_alpha_tables, get_investor_metrics
from webhook_engine import (
    init_webhooks_table,
    register_webhook,
    list_webhooks,
    delete_webhook
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

DEFAULT_PUBLIC_PORTAL_URL = "https://extrovertnerd.ravichauhanbhai26.workers.dev"


def get_public_portal_url() -> str:
    """Returns canonical public portal URL with trailing slash stripped."""
    raw = (os.getenv("PUBLIC_PORTAL_URL") or "").strip().rstrip("/")
    return raw or DEFAULT_PUBLIC_PORTAL_URL


def _strip_host_port(raw_host: str) -> str:
    h = (raw_host or "").split(",")[0].strip().lower()
    if h.startswith("["):
        end = h.find("]")
        return h[1:end] if end != -1 else h
    return h.split(":", 1)[0]


_SAFE_HOST_RE = re.compile(r"^[a-z0-9.-]{1,253}$")


def _extract_request_host(request: Request) -> str:
    proxy_secret = os.getenv("CLOUDFLARE_PROXY_SECRET", "").strip()
    custom_host = _strip_host_port(request.headers.get("x-extrovertnerd-host") or "")
    if custom_host and _SAFE_HOST_RE.fullmatch(custom_host):
        canonical_host = (urllib.parse.urlparse(get_public_portal_url()).hostname or "").lower()
        if proxy_secret:
            provided = (request.headers.get("x-extrovertnerd-proxy-secret") or "").strip()
            if provided and hmac.compare_digest(provided, proxy_secret):
                return custom_host
        elif canonical_host and custom_host == canonical_host:
            return custom_host

    client_host = request.client.host if request.client else ""
    trust_proxy = (
        client_host in ("127.0.0.1", "::1")
        or os.getenv("TRUSTED_PROXY", "").lower() in ("true", "1")
        or os.getenv("ENV", "dev").lower() == "production"
    )
    if trust_proxy:
        xfh = (request.headers.get("x-forwarded-host") or "").strip()
        if xfh:
            return _strip_host_port(xfh)
    return _strip_host_port(request.headers.get("host") or "")


def is_noindex_host(request: Request) -> bool:
    """Returns True when request arrives on a mirror/preview host rather than canonical or localhost."""
    host = _extract_request_host(request)
    if not host:
        return False
    canonical_host = (urllib.parse.urlparse(get_public_portal_url()).hostname or "").lower()
    if host in ("localhost", "127.0.0.1", "::1"):
        return False
    if canonical_host and host == canonical_host:
        return False
    return True


def _resolve_ledger_db_path() -> Optional[str]:
    """Locates promise_ledger.db without importing conflicting sub-app modules."""
    env_path = (os.getenv("LEDGER_DB_PATH") or "").strip()
    if env_path and os.path.exists(env_path):
        return env_path
    ledger_data_dir = (os.getenv("LEDGER_DATA_DIR") or "").strip()
    if ledger_data_dir:
        candidate = os.path.join(ledger_data_dir, "promise_ledger.db")
        if os.path.exists(candidate):
            return candidate
    try:
        from ledger_bridge import resolve_ledger_dir
        ldir = resolve_ledger_dir()
        if ldir:
            candidate = os.path.join(ldir, "data", "promise_ledger.db")
            if os.path.exists(candidate):
                return candidate
    except Exception:
        pass
    return None


_LEDGER_ENTITY_CACHE: Dict[str, Any] = {"ts": 0.0, "db_path": None, "map": {}}


def _normalize_entity_token(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip()


def _load_ledger_entity_map() -> Dict[str, str]:
    ledger_db = _resolve_ledger_db_path()
    if not ledger_db:
        return {}
    now_ts = time.time()
    empty_retry_s = 5.0
    ttl_s = empty_retry_s if not _LEDGER_ENTITY_CACHE["map"] else 120.0
    if (
        _LEDGER_ENTITY_CACHE["db_path"] == ledger_db
        and (now_ts - _LEDGER_ENTITY_CACHE["ts"]) < ttl_s
    ):
        return _LEDGER_ENTITY_CACHE["map"]

    mapping: Dict[str, str] = {}
    conn = None
    try:
        conn = sqlite3.connect(f"file:{ledger_db}?mode=ro", uri=True, timeout=5.0)
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT slug, name, aliases FROM entities WHERE tracked = 1").fetchall()
        for r in rows:
            slug = str(r["slug"] or "").strip()
            name = str(r["name"] or "").strip()
            if not slug:
                continue
            mapping[slug.lower()] = slug
            if name:
                mapping[name.lower()] = slug
                norm_n = _normalize_entity_token(name)
                if norm_n:
                    mapping[norm_n] = slug
            for alias in safe_json_loads(r["aliases"], []):
                al = str(alias or "").strip()
                if al:
                    mapping[al.lower()] = slug
                    norm_a = _normalize_entity_token(al)
                    if norm_a:
                        mapping[norm_a] = slug
    except Exception:
        pass
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
    _LEDGER_ENTITY_CACHE.update({"ts": now_ts, "db_path": ledger_db, "map": mapping})
    return mapping


def _match_ledger_entity_slug(entity_name: Optional[str]) -> Optional[str]:
    if not entity_name:
        return None
    raw = str(entity_name).strip()
    if not raw or raw.lower() in ("technology ecosystem", "general", "unknown"):
        return None
    mapping = _load_ledger_entity_map()
    if not mapping:
        return None
    low = raw.lower()
    if low in mapping:
        return mapping[low]
    norm = _normalize_entity_token(raw)
    if norm in mapping:
        return mapping[norm]
    return None


def _is_thin_story(s: Dict[str, Any]) -> bool:
    """Marks ultra-thin single-source blurbs noindex to protect crawl budget."""
    score = float(s.get("virality_score") or 0)
    text_blob = f"{s.get('summary') or ''} {s.get('why_it_matters') or ''}".strip()
    words = len(text_blob.split())
    conv = int(s.get("convergence_count") or 1)
    has_metrics = bool(s.get("metrics"))
    has_cve = bool(re.search(r"\bCVE-\d{4}-\d{4,}\b", f"{s.get('title') or ''} {text_blob}", re.I))
    return score < 60 and words < 40 and conv <= 1 and not has_metrics and not has_cve


def _extract_cve_ids(text: str) -> List[str]:
    seen = set()
    found: List[str] = []
    for m in re.findall(r"\bCVE-\d{4}-\d{4,8}\b", text or "", flags=re.I):
        up = m.upper()
        if up not in seen:
            seen.add(up)
            found.append(up)
    return found


def submit_indexnow_urls(urls: List[str]) -> Dict[str, Any]:
    """Submits updated canonical URLs to IndexNow when configured outside test mode."""
    key = (os.getenv("INDEXNOW_KEY") or "").strip()
    if not key or not re.fullmatch(r"[a-zA-Z0-9-]{8,128}", key):
        return {"submitted": 0, "reason": "indexnow_key_not_configured"}
    if os.getenv("LOCAL_TEST_MODE", "").lower() in ("true", "1"):
        return {"submitted": 0, "reason": "disabled_in_local_test_mode"}

    portal = get_public_portal_url()
    canon_host = (urllib.parse.urlparse(portal).hostname or "").lower()
    valid_urls = []
    for u in urls or []:
        s = str(u or "").strip()
        if not s:
            continue
        if s.startswith("/"):
            s = f"{portal}{s}"
        parsed = urllib.parse.urlparse(s)
        if parsed.scheme in ("http", "https") and (parsed.hostname or "").lower() == canon_host:
            valid_urls.append(s)

    if not valid_urls:
        return {"submitted": 0, "reason": "no_valid_canonical_urls"}

    payload = {
        "host": canon_host,
        "key": key,
        "keyLocation": f"{portal}/indexnow-key.txt",
        "urlList": valid_urls[:50],
    }
    try:
        r = requests.post("https://api.indexnow.org/indexnow", json=payload, timeout=4.0)
        return {"submitted": len(payload["urlList"]), "status_code": r.status_code}
    except Exception as err:
        return {"submitted": 0, "error": str(err)}


_GA_ID_RE = re.compile(r"^(G-[A-Z0-9]{6,20}|UA-\d{4,12}-\d{1,4})$", re.I)


def get_ga_measurement_id() -> str:
    raw = (os.getenv("GA_MEASUREMENT_ID") or "").strip()
    return raw if _GA_ID_RE.fullmatch(raw) else ""


templates.env.globals["get_public_portal_url"] = get_public_portal_url
templates.env.globals["get_ga_measurement_id"] = get_ga_measurement_id


def _is_agency_routes_enabled() -> bool:
    return os.getenv("ENABLE_AGENCY_ROUTES", "false").strip().lower() in ("true", "1", "yes")


def _get_session_secret() -> str:
    sec = os.getenv("PORTAL_SESSION_SECRET", "").strip()
    if not sec:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="PORTAL_SESSION_SECRET is not configured."
        )
    return sec


def _get_telegram_webhook_secret() -> str:
    return os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip()


def _sign_token(payload: Dict[str, Any]) -> str:
    secret = _get_session_secret()
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(secret.encode("utf-8"), b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def _verify_token(token: str) -> Optional[Dict[str, Any]]:
    secret = os.getenv("PORTAL_SESSION_SECRET", "").strip()
    if not secret or not token or "." not in token:
        return None
    try:
        b64, sig = token.split(".", 1)
        expected = hmac.new(secret.encode("utf-8"), b64.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        padded = b64 + "=" * (-len(b64) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        if data.get("exp", 0) < time.time():
            return None
        return data
    except Exception:
        return None


_CONSUMED_TOKEN_INIT_PATH: Optional[str] = None


def _is_token_revoked(jti: str) -> bool:
    global _CONSUMED_TOKEN_INIT_PATH
    if not jti:
        return False
    conn = None
    try:
        import vault as _v
        cur_db = _v.DB_PATH
        conn = get_db_connection()
        if _CONSUMED_TOKEN_INIT_PATH != cur_db:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS consumed_auth_tokens (
                    jti TEXT PRIMARY KEY,
                    exp INTEGER NOT NULL
                );
            """)
            conn.commit()
            _CONSUMED_TOKEN_INIT_PATH = cur_db
        row = conn.execute("SELECT 1 FROM consumed_auth_tokens WHERE jti = ?", (jti,)).fetchone()
        return row is not None
    except Exception:
        return False
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _get_portal_session(request: Request) -> Optional[Dict[str, Any]]:
    token = request.cookies.get("en_session", "")
    data = _verify_token(token)
    if not data or data.get("type") != "session":
        return None
    jti = str(data.get("jti") or "")
    if jti and _is_token_revoked(jti):
        return None
    return data


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if os.getenv("LOCAL_TEST_MODE", "false").lower() != "true":
        try:
            from hf_vault_sync import restore_vault_from_hf
            restore_vault_from_hf(only_if_missing=True)
        except Exception as hf_err:
            print(f"[LIFESPAN] HF restore notice: {hf_err}")

    init_vault()
    init_subscription_db()
    init_pager_db()
    init_agency_tables()
    init_alpha_tables()
    init_webhooks_table()
    try:
        from platforms.telegram_pro.dispatcher import init_dispatch_db
        init_dispatch_db()
    except Exception:
        pass
    try:
        from morning_pulse_engine import init_daily_editions_db
        init_daily_editions_db()
    except Exception:
        pass
    try:
        from platforms.telegram_pro.conviction_engine import init_conviction_db
        init_conviction_db()
    except Exception:
        pass
    try:
        from bot_service import init_bot_db
        init_bot_db()
    except Exception:
        pass

    if os.getenv("LOCAL_TEST_MODE", "false").lower() != "true":
        try:
            conn_clean = get_db_connection()
            cur_clean = conn_clean.execute(
                "DELETE FROM stories WHERE id LIKE 'saas_test_story_%' OR id LIKE 'master_test_story_%'"
            )
            conn_clean.commit()
            conn_clean.close()
            if cur_clean.rowcount:
                from vault import invalidate_vault_stats_cache
                invalidate_vault_stats_cache()
        except Exception:
            pass

    # Backfill semantic embeddings for historical stories in background
    if os.getenv("LOCAL_TEST_MODE", "false").lower() != "true":
        import threading
        def _backfill_embeddings():
            try:
                from semantic_engine import backfill_missing_embeddings
                backfill_missing_embeddings(batch_limit=2500)
            except Exception as bf_err:
                print(f"[LIFESPAN] Embedding backfill notice: {bf_err}")
            try:
                from alpha_tracker import track_story_lead_times
                track_story_lead_times(lookback_hours=360)
            except Exception as lt_err:
                print(f"[LIFESPAN] Lead-time backfill notice: {lt_err}")
            try:
                from ripple_engine import warm_all_intel_caches
                warm_all_intel_caches()
            except Exception as w_err:
                print(f"[LIFESPAN] Cache warmup notice: {w_err}")
        threading.Thread(target=_backfill_embeddings, daemon=True).start()

    # Self-healing check: if database is empty and autonomous daemon is disabled, seed in background
    daemon_enabled = os.getenv("ENABLE_AUTONOMOUS_DAEMON", "true").lower() in ("true", "1")
    stats = get_vault_stats()
    if stats.get("total_stories", 0) == 0 and not daemon_enabled:
        import threading
        def _seed_vault():
            try:
                from autonomous_engine import run_autonomous_cycle
                print("[LIFESPAN] Database empty on startup. Triggering initial intelligence seed...")
                run_autonomous_cycle(genre="ALL", dry_run=True)
            except Exception as e:
                print(f"[LIFESPAN] Seed error: {e}")
        threading.Thread(target=_seed_vault, daemon=True).start()

    # Start Telegram Interactive Bot Polling in background daemon thread
    bot_token = (
        os.getenv("TELEGRAM_BOT_TOKEN")
        or os.getenv("TELEGRAM_PRO_BOT_TOKEN")
        or os.getenv("ELEGRAM_BOT_TOKEN")
        or ""
    ).strip()
    if bot_token and os.getenv("ENABLE_BOT_SERVICE", "true").lower() in ("true", "1"):
        use_webhook = os.getenv("TELEGRAM_USE_WEBHOOK", "false").lower() in ("true", "1")
        portal_url = (os.getenv("PUBLIC_PORTAL_URL") or "").strip().rstrip("/")
        if use_webhook and portal_url.startswith("https://") and _get_telegram_webhook_secret():
            import threading
            def _register_webhook():
                try:
                    wh_url = f"{portal_url}/api/v1/telegram/webhook"
                    wh_secret = _get_telegram_webhook_secret()
                    r = requests.post(
                        f"https://api.telegram.org/bot{bot_token}/setWebhook",
                        json={"url": wh_url, "secret_token": wh_secret},
                        timeout=10,
                    )
                    print(f"[LIFESPAN] Telegram Webhook registered ({r.status_code}): {wh_url}")
                except Exception as we:
                    print(f"[LIFESPAN] Telegram Webhook registration notice: {we}")
            threading.Thread(target=_register_webhook, daemon=True).start()
        else:
            import threading
            def _start_bot():
                try:
                    from bot_service import run_bot_service
                    print("[LIFESPAN] Starting ExtrovertNerd Interactive Telegram Bot Service...")
                    run_bot_service()
                except Exception as e:
                    print(f"[LIFESPAN] Telegram Bot service notice: {e}")
            threading.Thread(target=_start_bot, daemon=True).start()

    # Start Autonomous 24/7 Intelligence Scheduler in background daemon thread
    if os.getenv("ENABLE_AUTONOMOUS_DAEMON", "true").lower() in ("true", "1"):
        import threading
        def _start_autonomous_daemon():
            time.sleep(5)  # Brief warmup to allow uvicorn worker to begin serving
            try:
                from autonomous_engine import AutonomousDaemon, check_and_dispatch_scheduled_editions
                print("[LIFESPAN] Checking pending scheduled editions on startup...")
                try:
                    check_and_dispatch_scheduled_editions(dry_run=False)
                except Exception as ex_init:
                    print(f"[LIFESPAN] Initial scheduled edition check notice: {ex_init}")

                interval_mins = int(os.getenv("AUTONOMOUS_INTERVAL", "60"))
                print(f"[LIFESPAN] Starting ExtrovertNerd 24/7 Autonomous Intelligence Daemon (every {interval_mins}m)...")
                daemon = AutonomousDaemon(
                    interval_minutes=interval_mins,
                    genre="ALL",
                    min_score=50,
                    max_per_channel=3
                )
                daemon.start(run_immediately=True)
            except Exception as e:
                print(f"[LIFESPAN] Autonomous Daemon notice: {e}")
        threading.Thread(target=_start_autonomous_daemon, daemon=True).start()

    if (
        os.getenv("ENV", "dev").lower() == "production"
        or os.getenv("ENABLE_LEDGER_MOUNT", "false").lower() in ("true", "1")
    ):
        import threading
        def _warmup_ledger():
            time.sleep(2)
            try:
                from ledger_bridge import ensure_ledger_started
                ok = ensure_ledger_started(wait_ready_s=28.0)
                print(f"[LIFESPAN] Tech Promise Ledger (/ledger) mount status: {'ONLINE' if ok else 'DEFERRED'}")
            except Exception as le:
                print(f"[LIFESPAN] Ledger warmup notice: {le}")
        threading.Thread(target=_warmup_ledger, daemon=True).start()

    yield
    try:
        from ledger_bridge import shutdown_ledger_process
        shutdown_ledger_process()
    except Exception:
        pass


app = FastAPI(
    title="ExtrovertNerd Enterprise Tech Intelligence API",
    description=(
        "Industrial-grade autonomous intelligence API delivering multi-source deduplicated tech news, "
        "chronological story arcs, extracted metrics (funding, CVEs, parameter counts), executive direct quotes, "
        "and pre-viral trend velocity feeds. Powers internal bots, public portals, and B2B subscribers."
    ),
    version="2.6.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan
)

os.makedirs(os.path.join(BASE_DIR, "static"), exist_ok=True)
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")

_RAW_ALLOWED_ORIGINS = os.getenv("ALLOWED_ORIGINS", "").strip()
if _RAW_ALLOWED_ORIGINS:
    _ALLOWED_ORIGINS = [o.strip() for o in _RAW_ALLOWED_ORIGINS.split(",") if o.strip()]
elif os.getenv("ENV", "dev").lower() == "production" and os.getenv("PUBLIC_PORTAL_URL", "").strip():
    _ALLOWED_ORIGINS = [os.getenv("PUBLIC_PORTAL_URL", "").strip().rstrip("/")]
else:
    _ALLOWED_ORIGINS = ["*"]

_ALLOW_CREDENTIALS = "*" not in _ALLOWED_ORIGINS

# Enable GZip compression for HTML/JSON/XML payloads > 500 bytes
app.add_middleware(GZipMiddleware, minimum_size=500)

# Enable CORS with strict credentialed-origin rule (never wildcard + credentials)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_ALLOWED_ORIGINS,
    allow_credentials=_ALLOW_CREDENTIALS,
    allow_methods=["*"],
    allow_headers=["*"],
)


_HTML_PAGE_CACHE: Dict[str, Any] = {}
_PUBLIC_FEED_CACHE: Dict[Any, Any] = {}
_SITEMAP_CACHE: Dict[str, Any] = {"ts": 0.0, "key": "", "xml": ""}
_API_BOOT_STAMP: int = int(time.time())
_MAX_HTML_CACHE_ENTRIES = 256


def _page_cache_key(request: Request, route_id: str) -> str:
    noindex_flag = int(bool(getattr(request.state, "seo_noindex", False)))
    return f"{route_id}:{noindex_flag}:{get_public_portal_url()}:{VAULT_DB_PATH}:{get_ga_measurement_id()}"


def _get_cached_html(cache_key: str, total_stories: int, ttl: float = 30.0) -> Optional[str]:
    cached = _HTML_PAGE_CACHE.get(cache_key)
    if cached and cached["total"] == total_stories and (time.time() - cached["ts"]) < ttl:
        return cached["html"]
    return None


def _set_cached_html(cache_key: str, total_stories: int, html_text: str) -> None:
    if len(_HTML_PAGE_CACHE) >= _MAX_HTML_CACHE_ENTRIES:
        oldest_key = next(iter(_HTML_PAGE_CACHE), None)
        if oldest_key is not None:
            _HTML_PAGE_CACHE.pop(oldest_key, None)
    _HTML_PAGE_CACHE[cache_key] = {"ts": time.time(), "total": total_stories, "html": html_text}


def _compute_public_etag(path: str, seo_noindex: bool = False) -> str:
    h_path = os.path.join(DATA_DIR, "health_status.json")
    mtime = int(os.path.getmtime(h_path)) if os.path.exists(h_path) else 0
    total = get_vault_stats().get("total_stories", 0)
    raw = f"{path}:noindex={int(seo_noindex)}:{get_ga_measurement_id()}"
    path_crc = zlib.crc32(raw.encode("utf-8")) & 0xFFFF
    return f'W/"{_API_BOOT_STAMP}-{mtime}-{total}-{path_crc:x}"'


@app.middleware("http")
async def add_rate_limit_and_security_headers(request: Request, call_next):
    """Injects standard security headers, SEO canonical state, 304 ETag short-circuit, and X-RateLimit headers."""
    p = request.url.path
    seo_noindex = is_noindex_host(request)
    request.state.public_portal_url = get_public_portal_url()
    request.state.seo_noindex = seo_noindex
    request.state.canonical_path = p or "/"

    is_cacheable_public = request.method == "GET" and (
        p in ("/", "/intel", "/arcs", "/radar", "/pricing", "/robots.txt", "/sitemap.xml", "/rss.xml", "/feed.json")
        or p.startswith(("/entity/", "/story/", "/arc/", "/cve/", "/api/v1/public/"))
    )
    is_sitemap_or_robots = p in ("/sitemap.xml", "/robots.txt")
    cache_ctrl = (
        "public, max-age=300, stale-while-revalidate=600"
        if is_sitemap_or_robots
        else "public, max-age=60, stale-while-revalidate=300"
    )
    etag = None
    if is_cacheable_public:
        try:
            etag = _compute_public_etag(p, seo_noindex=seo_noindex)
            if request.headers.get("if-none-match") == etag:
                return Response(
                    status_code=304,
                    headers={
                        "ETag": etag,
                        "Cache-Control": cache_ctrl,
                    },
                )
        except Exception:
            etag = None

    response: Response = await call_next(request)
    is_ledger_embed = p.startswith("/ledger/embed/")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    if not is_ledger_embed:
        response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    csp_ancestors = "*" if is_ledger_embed else "'none'"
    response.headers.setdefault(
        "Content-Security-Policy",
        f"object-src 'none'; base-uri 'self'; form-action 'self' https://checkout.stripe.com; frame-ancestors {csp_ancestors}",
    )
    if request.method == "GET":
        if p.startswith("/static/"):
            response.headers.setdefault("Cache-Control", "public, max-age=86400")
        elif is_cacheable_public and response.status_code == 200:
            response.headers.setdefault("Cache-Control", cache_ctrl)
            if etag:
                response.headers.setdefault("ETag", etag)
    if os.getenv("ENV", "dev").lower() == "production":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    key = request.headers.get("x-api-key") or request.query_params.get("api_key")
    if key:
        try:
            quota = get_key_quota_info(key, client_ip=_get_client_ip(request))
        except HTTPException as auth_exc:
            return JSONResponse(status_code=auth_exc.status_code, content={"detail": auth_exc.detail})
        if quota:
            response.headers["X-RateLimit-Limit"] = str(quota.get("daily_limit", 100))
            response.headers["X-RateLimit-Remaining"] = str(quota.get("remaining", 100))
            response.headers["X-RateLimit-Tier"] = str(quota.get("tier", "free"))
    return response


def safe_json_loads(val: Any, default: Any = None) -> Any:
    """Safely deserializes SQLite JSON strings into native Python objects."""
    if val is None:
        return default if default is not None else []
    if isinstance(val, (list, dict)):
        return val
    try:
        return json.loads(val)
    except Exception:
        return default if default is not None else []


_ENDPOINT_RATE_CACHE: Dict[str, List[float]] = {}


def _check_endpoint_rate_limit(bucket: str, max_calls: int = 10, window_seconds: int = 60) -> None:
    """In-process sliding-window rate limiter for sensitive auth/billing endpoints."""
    now = time.time()
    if len(_ENDPOINT_RATE_CACHE) > 256:
        stale = [k for k, ts_list in _ENDPOINT_RATE_CACHE.items() if not ts_list or (now - ts_list[-1]) >= 3600]
        for k in stale:
            _ENDPOINT_RATE_CACHE.pop(k, None)
    hits = [t for t in _ENDPOINT_RATE_CACHE.get(bucket, []) if now - t < window_seconds]
    if len(hits) >= max_calls:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests. Please wait before trying again."
        )
    hits.append(now)
    _ENDPOINT_RATE_CACHE[bucket] = hits


def _sanitize_http_url(url: Any, fallback: str = "") -> str:
    """Allows only http:// and https:// URLs to prevent javascript:/data: XSS."""
    if not url:
        return fallback
    s = str(url).strip()
    if s.lower().startswith(("http://", "https://")):
        return s
    return fallback


def _resolve_public_base_url(request: Request) -> str:
    """Returns canonical portal base URL without trusting arbitrary Host headers in production."""
    configured = os.getenv("PUBLIC_PORTAL_URL", "").strip().rstrip("/")
    if configured:
        return configured
    if os.getenv("ENV", "dev").lower() == "production":
        return get_public_portal_url()
    return str(request.base_url).rstrip("/")


def _validate_portal_redirect_url(raw_url: Any, fallback_url: str, request: Request) -> str:
    """Prevents open redirects in Stripe checkout/portal URLs by enforcing same-origin."""
    if not raw_url:
        return fallback_url
    candidate = str(raw_url).strip()
    if candidate.startswith("/") and not candidate.startswith("//"):
        return f"{_resolve_public_base_url(request)}{candidate}"
    parsed = urllib.parse.urlparse(candidate)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(status_code=400, detail="Invalid redirect URL.")
    base_parsed = urllib.parse.urlparse(_resolve_public_base_url(request))
    req_parsed = urllib.parse.urlparse(str(request.base_url).rstrip("/"))
    allowed_netlocs = {base_parsed.netloc.lower(), req_parsed.netloc.lower()}
    if parsed.netloc.lower() not in allowed_netlocs:
        raise HTTPException(status_code=400, detail="Redirect URL must match portal origin.")
    return candidate


def _verify_csrf_origin(request: Request) -> None:
    """Rejects cross-site browser requests on cookie-authenticated mutations."""
    sec_fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()
    if sec_fetch_site in ("cross-site",):
        raise HTTPException(status_code=403, detail="Cross-site mutation rejected.")

    origin = request.headers.get("origin", "").strip()
    referer = request.headers.get("referer", "").strip()
    source_url = origin or referer
    if not source_url:
        if os.getenv("ENV", "dev").lower() == "production" and sec_fetch_site not in ("same-origin", "none", ""):
            raise HTTPException(status_code=403, detail="Missing Origin/Referer on mutation.")
        return

    parsed_src = urllib.parse.urlparse(source_url)
    origin_pair = (parsed_src.scheme.lower(), parsed_src.netloc.lower())
    base_parsed = urllib.parse.urlparse(_resolve_public_base_url(request))
    allowed = {(base_parsed.scheme.lower(), base_parsed.netloc.lower())}
    if os.getenv("ENV", "dev").lower() != "production":
        req_parsed = urllib.parse.urlparse(str(request.base_url).rstrip("/"))
        allowed.add((req_parsed.scheme.lower(), req_parsed.netloc.lower()))
    for o in _ALLOWED_ORIGINS:
        if o != "*":
            po = urllib.parse.urlparse(o)
            allowed.add((po.scheme.lower(), po.netloc.lower()))
    if origin_pair not in allowed:
        raise HTTPException(status_code=403, detail="Cross-origin mutation rejected.")


def _consume_magic_jti(jti: str, exp: int) -> bool:
    """Enforces single-use magic-link consumption via SQLite ledger."""
    if not jti:
        return False
    conn = get_db_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS consumed_auth_tokens (
            jti TEXT PRIMARY KEY,
            exp INTEGER NOT NULL
        );
    """)
    conn.execute("DELETE FROM consumed_auth_tokens WHERE exp < ?", (int(time.time()),))
    cur = conn.execute(
        "INSERT OR IGNORE INTO consumed_auth_tokens (jti, exp) VALUES (?, ?)",
        (jti, int(exp))
    )
    conn.commit()
    conn.close()
    return cur.rowcount == 1


def serialize_story_row(r: Any) -> Dict[str, Any]:
    """Transforms a raw SQLite story row or dictionary into an enterprise-ready JSON document."""
    d = dict(r) if not isinstance(r, dict) else dict(r)
    d.pop("raw_json", None)
    d["link"] = _sanitize_http_url(d.get("link"), "")
    d["image_url"] = _sanitize_http_url(d.get("image_url"), "")
    d["metrics"] = safe_json_loads(d.get("metrics"), [])
    d["key_quotes"] = safe_json_loads(d.get("key_quotes"), [])
    d["key_people"] = safe_json_loads(d.get("key_people"), [])
    d["tech_tags"] = safe_json_loads(d.get("tech_tags"), [])
    d["executive_impact"] = safe_json_loads(d.get("executive_impact"), {})
    d["key_developments"] = safe_json_loads(d.get("key_developments"), [])
    d["arc_timeline"] = safe_json_loads(d.get("arc_timeline"), [])

    src = str(d.get("source") or "Verified").strip()
    src_low = src.lower()
    sid_low = str(d.get("id") or "").lower()
    cat_low = str(d.get("category") or "").lower()
    title_low = str(d.get("title") or "").lower()

    if "arxiv" in src_low or "hugging face" in src_low or sid_low.startswith(("hf_", "arxiv_")):
        d["signal_origin"] = "EARLY RESEARCH"
    elif "hacker news" in src_low or "reddit" in src_low or sid_low.startswith(("hn_", "reddit_")):
        d["signal_origin"] = "EARLY DEV SIGNAL"
    elif "cve-" in title_low or "security" in cat_low or "cyber" in cat_low:
        d["signal_origin"] = "THREAT ADVISORY"
    else:
        d["signal_origin"] = "VERIFIED WIRE"

    sources_seen = []
    for s_name in [src] + [str(ch.get("source") or "").strip() for ch in d["arc_timeline"] if isinstance(ch, dict)]:
        if s_name and s_name not in sources_seen:
            sources_seen.append(s_name)
    d["convergence_sources"] = sources_seen
    d["convergence_count"] = len(sources_seen)

    exec_imp = d["executive_impact"] if isinstance(d["executive_impact"], dict) else {}
    metrics_list = d["metrics"] if isinstance(d["metrics"], list) else []
    evidence_parts = []
    if metrics_list:
        evidence_parts.append("Verified figures: " + ", ".join(str(m) for m in metrics_list[:3]))
    if exec_imp.get("developer_engineer"):
        evidence_parts.append(str(exec_imp["developer_engineer"]))
    elif d.get("why_it_matters"):
        evidence_parts.append(str(d["why_it_matters"]))
    d["signal_vs_reality"] = {
        "claim": d.get("title") or "",
        "evidence": " | ".join(evidence_parts) if evidence_parts else "Awaiting multi-source corroboration.",
    }
    return d


# ============================================================
#  1. HEALTH, METRICS & KEY MANAGEMENT
# ============================================================
def _quick_sqlite_alive() -> bool:
    conn = None
    try:
        conn = get_db_connection()
        conn.execute("SELECT 1 FROM stories LIMIT 1").fetchone()
        return True
    except Exception:
        return False
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


@app.head("/health", include_in_schema=False)
@app.head("/api/v1/health", include_in_schema=False)
def api_health_head():
    """Zero-body HEAD heartbeat with live SQLite check for uptime monitors."""
    return Response(status_code=200 if _quick_sqlite_alive() else 503)


@app.api_route("/ping", methods=["GET", "HEAD"], include_in_schema=False)
def api_ping():
    """Ultra-lightweight 11-byte keep-alive endpoint."""
    return {"ok": True}


@app.get("/health", tags=["System & Health"], include_in_schema=False)
@app.get("/api/v1/health", tags=["System & Health"])
def api_health():
    """System heartbeat with live SQLite verification, daemon telemetry freshness, and Ledger status."""
    conn = None
    try:
        conn = get_db_connection()
        row = conn.execute("SELECT COUNT(*) FROM stories").fetchone()
        live_story_count = int(row[0]) if row else 0
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Database connection error: {str(e)}")
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    stats = get_vault_stats()
    bot_state = {}
    try:
        from bot_service import get_bot_runtime_state
        bot_state = get_bot_runtime_state()
    except Exception:
        pass

    pipeline_health: Dict[str, Any] = {}
    degraded_reasons: List[str] = []
    h_path = os.path.join(DATA_DIR, "health_status.json")
    if os.path.exists(h_path):
        try:
            with open(h_path, "r", encoding="utf-8") as hf:
                pipeline_health = json.load(hf)
            if str(pipeline_health.get("status", "")).upper() in ("DEGRADED", "FAILED", "CRITICAL"):
                degraded_reasons.append(f"pipeline_status={pipeline_health.get('status')}")
            last_ts = str(pipeline_health.get("last_cycle_timestamp") or "")
            if last_ts and os.getenv("ENV", "dev").lower() == "production":
                try:
                    dt = datetime.fromisoformat(last_ts.replace("Z", "+00:00"))
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    age_h = (datetime.now(timezone.utc) - dt).total_seconds() / 3600.0
                    if age_h > 4.0:
                        degraded_reasons.append(f"pipeline_stale_{round(age_h, 1)}h")
                except Exception:
                    pass
        except Exception as h_err:
            degraded_reasons.append(f"health_file_corrupt: {h_err}")

    ledger_db = _resolve_ledger_db_path()
    overall_status = "degraded" if degraded_reasons else "healthy"

    return {
        "status": overall_status,
        "service": "ExtrovertNerd Intelligence API",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "degraded_reasons": degraded_reasons,
        "database": {
            "status": "connected",
            "indexed_stories": live_story_count,
            "cached_stories": stats.get("total_stories", 0),
            "categories": len(stats.get("by_category", {})),
        },
        "pipeline": {
            "status": pipeline_health.get("status", "UNKNOWN"),
            "last_cycle_timestamp": pipeline_health.get("last_cycle_timestamp"),
            "stories_harvested": pipeline_health.get("stories_harvested", 0),
        },
        "ledger": {
            "db_present": bool(ledger_db),
        },
        "telegram": {
            "bot_token_configured": bool(
                os.getenv("TELEGRAM_BOT_TOKEN")
                or os.getenv("TELEGRAM_PRO_BOT_TOKEN")
                or os.getenv("ELEGRAM_BOT_TOKEN")
            ),
            "vip_channel_configured": bool(os.getenv("TELEGRAM_VIP_CHANNEL_ID") or os.getenv("TELEGRAM_CHANNEL_VIP")),
            "bot_service_status": bot_state,
        },
    }


@app.get("/api/v1/stats", tags=["System & Health"])
def api_stats(auth: Dict[str, Any] = Depends(authenticate_api_key)):
    """Returns database vault statistics, category distributions, and storage metrics."""
    stats = get_vault_stats()
    stats["client_tier"] = auth.get("tier")
    stats["remaining_quota"] = auth.get("remaining")
    return stats


@app.get("/api/v1/keys/verify", tags=["API Key & Monetization"])
def verify_key(auth: Dict[str, Any] = Depends(authenticate_api_key)):
    """Verifies the caller's API key, returns active subscription tier, limits, and usage."""
    return {
        "status": "active",
        "tier": auth.get("tier"),
        "owner": auth.get("owner"),
        "daily_limit": auth.get("daily_limit"),
        "used_today": auth.get("used_today"),
        "remaining_today": auth.get("remaining")
    }


@app.post("/api/v1/keys/generate", tags=["API Key & Monetization"])
def create_key(
    tier: str = Query("free", description="Subscription tier: free, pro, ultra, enterprise"),
    owner: str = Query(..., description="Subscriber email or organization name"),
    auth: Dict[str, Any] = Depends(authenticate_api_key)
):
    """(Admin Only) Generates a new cryptographically secure API key for subscribers (stored hashed)."""
    if not is_admin_configured() or auth.get("tier") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required to generate commercial API keys."
        )
    return generate_new_api_key(tier=tier, owner=owner)


@app.post("/api/v1/keys/revoke", tags=["API Key & Monetization"])
def revoke_key_endpoint(
    payload: Dict[str, Any],
    auth: Dict[str, Any] = Depends(authenticate_api_key)
):
    """(Admin Only) Revokes an API key by raw key, SHA-256 hash, or key_prefix."""
    if not is_admin_configured() or auth.get("tier") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required to revoke API keys."
        )
    identifier = str(payload.get("identifier") or payload.get("api_key") or payload.get("key_hash") or "").strip()
    reason = str(payload.get("reason") or "admin_revoked").strip()
    if not identifier:
        raise HTTPException(status_code=400, detail="identifier, api_key, or key_hash is required.")
    revoked = revoke_api_key(identifier, reason=reason)
    if not revoked:
        raise HTTPException(status_code=404, detail="API key not found.")
    return {"status": "revoked", "key_prefix": revoked.get("key_prefix"), "key_hash": revoked.get("key_hash"), "owner": revoked.get("owner")}


@app.get("/api/v1/keys", tags=["API Key & Monetization"])
def list_keys_endpoint(
    include_revoked: bool = Query(True),
    auth: Dict[str, Any] = Depends(authenticate_api_key)
):
    """(Admin Only) Lists hashed API key metadata (never plaintext secrets)."""
    if not is_admin_configured() or auth.get("tier") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required to list API keys."
        )
    return {"keys": list_api_keys(include_revoked=include_revoked)}


# ============================================================
#  2. CORE INTELLIGENCE & TOP STORIES
# ============================================================
@app.get("/api/v1/stories/top", tags=["Stories & Radar"])
def get_top_stories(
    limit: int = Query(10, ge=1, le=50, description="Number of stories to return"),
    domain: Optional[str] = Query(None, description="Optional domain filter"),
    min_score: int = Query(50, ge=0, le=100, description="Minimum virality score filter"),
    auth: Dict[str, Any] = Depends(authenticate_api_key)
):
    """
    Fetches top-ranked stories sorted by virality score.
    Includes extracted quantitative metrics ($ funding, CVEs, parameter counts),
    direct quotes, and chronological story arc metadata.
    """
    conn = get_db_connection()
    cursor = conn.cursor()

    query = """
        SELECT * FROM stories
        WHERE virality_score >= ?
    """
    params: List[Any] = [min_score]

    if domain and domain.upper() != "ALL":
        query += " AND category LIKE ?"
        params.append(f"%{domain}%")

    query += " ORDER BY virality_score DESC, harvested_at DESC LIMIT ?"
    params.append(limit)

    cursor.execute(query, params)
    rows = [serialize_story_row(r) for r in cursor.fetchall()]
    conn.close()

    return {
        "count": len(rows),
        "tier": auth.get("tier"),
        "stories": rows
    }


@app.get("/api/v1/stories/radar", tags=["Stories & Radar"])
def get_domain_radar(
    per_category: int = Query(4, ge=1, le=10, description="Stories per category"),
    hours: int = Query(48, ge=1, le=168, description="Timeframe cutoff in hours"),
    auth: Dict[str, Any] = Depends(authenticate_api_key)
):
    """Fetches high-signal stories grouped by category across all technical verticals."""
    digest = get_categorized_digest(hours=hours, per_category_limit=per_category)
    cleaned_digest = {}
    for cat, items in digest.items():
        cleaned_digest[cat] = [serialize_story_row(i) for i in items]
    return {
        "timeframe_hours": hours,
        "categories_count": len(cleaned_digest),
        "radar": cleaned_digest
    }


@app.get("/api/v1/stories/contrarian", tags=["Stories & Radar"])
def get_contrarian_feed(limit: int = Query(10, ge=1, le=25)):
    """Public Contrarian Radar: surfaces high-virality stories sorted by community Overhype %."""
    from platforms.telegram_pro.conviction_engine import get_conviction_stats
    conn = get_db_connection()
    rows = conn.execute(
        "SELECT * FROM stories WHERE virality_score >= 70 ORDER BY virality_score DESC, harvested_at DESC LIMIT 30"
    ).fetchall()
    conn.close()

    items = []
    for r in rows:
        d = serialize_story_row(r)
        stats = get_conviction_stats(str(d.get("id", "")))
        real_votes = int(stats.get("total_votes", 0) or 0)
        overhype_pct = 100 - int(stats.get("signal_pct", 50)) if real_votes > 0 else 0
        d["conviction"] = {
            "signal_pct": stats.get("signal_pct", 0),
            "overhype_pct": overhype_pct,
            "votes": real_votes,
        }
        items.append(d)

    items.sort(key=lambda x: (x["conviction"]["overhype_pct"], x.get("virality_score", 0)), reverse=True)
    return {"count": len(items[:limit]), "stories": items[:limit]}


@app.get("/api/v1/stories/sample/pdf", tags=["Stories & Radar"])
def download_sample_pdf(request: Request):
    """Sample PDF endpoint removed for public users; free visitors get 1 full PDF dossier per day."""
    if not _is_pro_request(request):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Public sample PDF is disabled. Free users get 1 full story PDF dossier per day; upgrade to Pro for unlimited access."
        )
    conn = get_db_connection()
    row = conn.execute("SELECT id FROM stories ORDER BY virality_score DESC, harvested_at DESC LIMIT 1").fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="No stories available.")
    sid = str(row[0])
    cached_pdf = os.path.join(DOSSIER_DIR, f"ExtrovertNerd_Dossier_{sid[:14]}.pdf")
    pdf_path = cached_pdf if os.path.exists(cached_pdf) else generate_story_pdf_dossier(sid)
    return FileResponse(path=pdf_path, media_type="application/pdf", filename=os.path.basename(pdf_path))


def _is_pro_request(request: Request) -> Optional[Dict[str, Any]]:
    """Checks if the incoming request carries a Pro/Ultra API key or an active Pro/Ultra portal session."""
    api_key = request.headers.get("x-api-key") or request.query_params.get("api_key")
    if api_key:
        quota = get_key_quota_info(api_key, client_ip=_get_client_ip(request))
        if quota and quota.get("tier") in ("pro", "ultra", "vip", "enterprise", "admin"):
            return {"mode": "api_key", "email": quota.get("owner", ""), "user_id": None, "tier": quota.get("tier")}
    sess = _get_portal_session(request)
    if sess:
        sub = get_subscription_by_email_or_customer(email=sess.get("email", ""))
        if sub and sub.get("is_pro"):
            return {"mode": "session", "email": sess.get("email", ""), "user_id": int(sub["user_id"]), "tier": sub.get("tier", "pro")}
    return None


def _is_ultra_request(request: Request) -> Optional[Dict[str, Any]]:
    """Checks if the incoming request carries an Ultra/Enterprise API key or an active Ultra portal session."""
    api_key = request.headers.get("x-api-key") or request.query_params.get("api_key")
    if api_key:
        quota = get_key_quota_info(api_key, client_ip=_get_client_ip(request))
        if quota and quota.get("tier") in ("ultra", "vip", "enterprise", "admin"):
            return {"mode": "api_key", "email": quota.get("owner", ""), "user_id": None, "tier": quota.get("tier")}
    sess = _get_portal_session(request)
    if sess:
        sub = get_subscription_by_email_or_customer(email=sess.get("email", ""))
        if sub and sub.get("is_ultra"):
            return {"mode": "session", "email": sess.get("email", ""), "user_id": int(sub["user_id"]), "tier": sub.get("tier", "ultra")}
    return None


def _get_client_ip(request: Request) -> str:
    """Extracts client IP cleanly using the hardened proxy-aware extractor."""
    from auth_manager import _get_anon_client_ip
    return _get_anon_client_ip(request)


def _check_and_consume_free_daily_pdf(request: Request) -> bool:
    """Atomically enforces 1 free story PDF download per IP per UTC day."""
    client_ip = _get_client_ip(request)
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    conn = get_db_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS free_pdf_daily_usage (
            client_ip TEXT,
            usage_date TEXT,
            count INTEGER DEFAULT 0,
            PRIMARY KEY (client_ip, usage_date)
        );
    """)
    cur = conn.execute(
        """
        INSERT INTO free_pdf_daily_usage (client_ip, usage_date, count)
        VALUES (?, ?, 1)
        ON CONFLICT(client_ip, usage_date) DO UPDATE SET count = free_pdf_daily_usage.count + 1
        WHERE free_pdf_daily_usage.count < 1
        """,
        (client_ip, today_str),
    )
    allowed = (cur.rowcount or 0) == 1
    conn.commit()
    conn.close()
    return allowed


@app.get("/api/v1/stories/{story_id}/pdf", tags=["Stories & Radar"])
def download_story_pdf(story_id: str, request: Request):
    """Generates and returns the 2-page institutional PDF memorandum (1/day free, unlimited for Pro)."""
    if not re.match(r"^[a-zA-Z0-9_-]{1,64}$", story_id):
        raise HTTPException(status_code=400, detail="Invalid story ID format.")

    _check_endpoint_rate_limit(f"pdf_burst:{_get_client_ip(request)}", max_calls=15, window_seconds=60)
    is_pro = bool(_is_pro_request(request))
    if not is_pro and not _check_and_consume_free_daily_pdf(request):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Free daily limit reached (1 PDF dossier per day). Upgrade to ExtrovertNerd Pro ($29/mo) for unlimited PDF dossiers."
        )

    cached_pdf = os.path.join(DOSSIER_DIR, f"ExtrovertNerd_Dossier_{story_id[:14]}.pdf")
    if os.path.exists(cached_pdf):
        pdf_path = cached_pdf
    else:
        try:
            pdf_path = generate_story_pdf_dossier(story_id)
            import gc
            gc.collect()
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e))
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to generate PDF dossier: {str(e)}")

    if not os.path.exists(pdf_path):
        raise HTTPException(status_code=404, detail="PDF dossier file not found.")

    return FileResponse(
        path=pdf_path,
        media_type="application/pdf",
        filename=os.path.basename(pdf_path)
    )


@app.get("/api/v1/reports/battlecard/{entity}/pdf", tags=["Institutional Intelligence"])
def download_battlecard_pdf(entity: str, request: Request, limit: int = Query(12, ge=1, le=25)):
    """(Pro/Enterprise) Generates and returns a Company / Competitor Battlecard PDF."""
    if not _is_pro_request(request):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Active Pro subscription or Pro API key required.")
    _check_endpoint_rate_limit(f"pro_pdf:{_get_client_ip(request)}", max_calls=20, window_seconds=60)
    if not re.match(r"^[a-zA-Z0-9 ._-]{1,64}$", entity):
        raise HTTPException(status_code=400, detail="Invalid entity format.")
    pdf_path = generate_battlecard_pdf(entity, limit=limit)
    return FileResponse(path=pdf_path, media_type="application/pdf", filename=os.path.basename(pdf_path))


@app.get("/api/v1/reports/dealflow/pdf", tags=["Institutional Intelligence"])
def download_dealflow_pdf(request: Request, limit: int = Query(18, ge=1, le=40)):
    """(Pro/Enterprise) Generates and returns the Venture & M&A Deal Flow PDF."""
    if not _is_pro_request(request):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Active Pro subscription or Pro API key required.")
    _check_endpoint_rate_limit(f"pro_pdf:{_get_client_ip(request)}", max_calls=20, window_seconds=60)
    pdf_path = generate_dealflow_pdf(limit=limit)
    return FileResponse(path=pdf_path, media_type="application/pdf", filename=os.path.basename(pdf_path))


@app.get("/api/v1/reports/dealflow/export", tags=["Institutional Intelligence"])
def export_dealflow_data(request: Request, format: str = Query("csv", pattern="^(csv|markdown|json)$"), limit: int = Query(25, ge=1, le=60)):
    """(Pro/Enterprise) Exports structured Venture & M&A Deal Flow records as CSV, Markdown, or JSON."""
    if not _is_pro_request(request):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Active Pro subscription or Pro API key required.")
    conn = get_db_connection()
    rows = conn.execute("""
        SELECT * FROM stories
        WHERE category LIKE '%Business%' OR category LIKE '%Venture%'
           OR title LIKE '%raises%' OR title LIKE '%funding%' OR title LIKE '%valuation%' OR metrics LIKE '%$%'
        ORDER BY virality_score DESC, harvested_at DESC LIMIT ?
    """, (limit * 2,)).fetchall()
    conn.close()
    items = [serialize_story_row(r) for r in rows][:limit]
    if format == "csv":
        return Response(content=_stories_to_csv(items), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=extrovertnerd_dealflow.csv"})
    if format == "markdown":
        return Response(content=_stories_to_markdown("ExtrovertNerd Deal Flow", items), media_type="text/markdown", headers={"Content-Disposition": "attachment; filename=extrovertnerd_dealflow.md"})
    return {"count": len(items), "deals": items}


@app.get("/api/v1/reports/security/pdf", tags=["Institutional Intelligence"])
def download_security_brief_pdf(request: Request, limit: int = Query(15, ge=1, le=40)):
    """(Pro/Enterprise) Generates and returns the CTO & Security Threat Advisory Brief PDF."""
    if not _is_pro_request(request):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Active Pro subscription or Pro API key required.")
    _check_endpoint_rate_limit(f"pro_pdf:{_get_client_ip(request)}", max_calls=20, window_seconds=60)
    pdf_path = generate_security_brief_pdf(limit=limit)
    return FileResponse(path=pdf_path, media_type="application/pdf", filename=os.path.basename(pdf_path))


@app.get("/api/v1/reports/digest/pdf", tags=["Institutional Intelligence"])
def download_executive_digest_pdf(
    request: Request,
    scope: str = Query("executive", pattern="^(executive|watchlist)$"),
    limit: int = Query(12, ge=1, le=25),
):
    """(Pro/Enterprise) Generates an Executive Digest PDF or a Custom Watchlist Briefing PDF."""
    pro_ctx = _is_pro_request(request)
    if not pro_ctx:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Active Pro subscription or Pro API key required.")
    _check_endpoint_rate_limit(f"pro_pdf:{_get_client_ip(request)}", max_calls=20, window_seconds=60)
    watchlist_keywords: Optional[List[str]] = None
    if scope == "watchlist":
        uid = pro_ctx.get("user_id")
        if uid is None and pro_ctx.get("email"):
            uid = derive_web_user_id(pro_ctx["email"])
        if uid is not None:
            conn = get_db_connection()
            _ensure_watchlist_table(conn)
            kw_rows = conn.execute("SELECT keyword FROM user_watchlist WHERE user_id = ? ORDER BY added_at DESC", (uid,)).fetchall()
            conn.close()
            watchlist_keywords = [r[0] for r in kw_rows]
    pdf_path = generate_executive_digest_pdf(limit=limit, watchlist_keywords=watchlist_keywords)
    return FileResponse(path=pdf_path, media_type="application/pdf", filename=os.path.basename(pdf_path))


@app.get("/api/v1/stories/{story_id}", tags=["Stories & Radar"])
def get_single_story(
    story_id: str,
    auth: Dict[str, Any] = Depends(authenticate_api_key)
):
    """Fetches full details for an individual story by its deterministic ID."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM stories WHERE id = ?", (story_id,))
    row = cursor.fetchone()
    conn.close()

    if not row:
        raise HTTPException(status_code=404, detail=f"Story with ID '{story_id}' not found.")

    return serialize_story_row(row)


@app.post("/api/v1/stories/{story_id}/ask", tags=["Stories & Radar"])
async def ask_story_ai(
    story_id: str,
    payload: Dict[str, Any],
    request: Request,
    auth: Dict[str, Any] = Depends(authenticate_api_key)
):
    """Runs ZeroGPU AI analysis or custom Q&A grounded in a specific story (non-blocking)."""
    _check_endpoint_rate_limit(f"ask:{_get_client_ip(request)}", max_calls=12, window_seconds=60)
    if not re.match(r"^[a-zA-Z0-9_-]{1,64}$", story_id):
        raise HTTPException(status_code=400, detail="Invalid story ID format.")
    conn = get_db_connection()
    row = conn.execute("SELECT * FROM stories WHERE id = ?", (story_id,)).fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail=f"Story with ID '{story_id}' not found.")

    story_dict = serialize_story_row(row)
    vector = str(payload.get("vector") or "").strip() or None
    question = str(payload.get("question") or "").strip()[:300] or None

    from platforms.telegram_pro.interrogate_engine import answer_story_question
    res = await run_in_threadpool(answer_story_question, story_dict, vector_key=vector, question=question)
    return {
        "story_id": story_id,
        "answer": res["answer"],
        "cached": res["cached"],
        "source": res["source"],
    }


def _stories_to_csv(rows: List[Dict[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "title", "category", "virality_score", "source", "metrics", "why_it_matters", "link"])
    for r in rows:
        writer.writerow([
            r.get("id", ""),
            r.get("title", ""),
            r.get("category", ""),
            r.get("virality_score", 0),
            r.get("source", ""),
            " | ".join(str(m) for m in (r.get("metrics") or [])),
            r.get("why_it_matters", ""),
            r.get("link", "")
        ])
    return buf.getvalue()


def _stories_to_markdown(title: str, rows: List[Dict[str, Any]]) -> str:
    lines = [f"# {title}", ""]
    for i, r in enumerate(rows, 1):
        lines.append(f"## {i}. {r.get('title', '')}")
        lines.append(f"- **Category:** {r.get('category', 'TECH')} | **Score:** {r.get('virality_score', 0)}/100 | **Source:** {r.get('source', '')}")
        if r.get("metrics"):
            lines.append(f"- **Metrics:** {', '.join(str(m) for m in r['metrics'])}")
        if r.get("why_it_matters"):
            lines.append(f"- **Strategic Impact:** {r['why_it_matters']}")
        if r.get("link"):
            lines.append(f"- **Source:** {r['link']}")
        lines.append("")
    return "\n".join(lines)


@app.get("/api/v1/search", tags=["Stories & Radar"])
def search_stories(
    request: Request = None,
    q: str = Query(..., min_length=2, description="Search keyword or phrase"),
    limit: int = Query(25, ge=1, le=100),
    format: str = Query("json", pattern="^(json|csv|markdown)$"),
    auth: Dict[str, Any] = Depends(authenticate_api_key)
):
    """BM25-ranked FTS5 full-text search across titles, summaries, entities, and strategic impact."""
    if request is not None:
        _check_endpoint_rate_limit(f"search:{_get_client_ip(request)}", max_calls=30, window_seconds=60)
    raw_rows = search_stories_fts(q, limit=limit)
    rows = [serialize_story_row(r) for r in raw_rows]

    if format == "csv":
        return Response(
            content=_stories_to_csv(rows),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=extrovertnerd_search.csv"}
        )
    if format == "markdown":
        return Response(
            content=_stories_to_markdown(f"ExtrovertNerd Search: {q}", rows),
            media_type="text/markdown",
            headers={"Content-Disposition": "attachment; filename=extrovertnerd_search.md"}
        )

    return {
        "query": q,
        "count": len(rows),
        "results": rows
    }


@app.get("/api/v1/battlecard/{entity}", tags=["Institutional Intelligence"])
def get_entity_battlecard_api(
    entity: str,
    limit: int = Query(8, ge=1, le=25),
    format: str = Query("json", pattern="^(json|csv|markdown)$"),
    auth: Dict[str, Any] = Depends(authenticate_api_key)
):
    """(Pro/Enterprise) Returns a live competitor/company battlecard synthesized from tech_vault.db."""
    if auth.get("tier") not in ("pro", "ultra", "vip", "enterprise", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Pro tier API key required for Battlecards.")
    from platforms.telegram_pro.terminal_features import generate_entity_battlecard
    bc = generate_entity_battlecard(entity, limit=limit)
    safe_slug = re.sub(r"[^a-zA-Z0-9._-]", "_", entity.strip().lower()).strip("._")[:48] or "entity"
    if format == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["entity", "date", "score", "title", "link"])
        for mv in bc.get("recent_moves", []):
            writer.writerow([bc["entity"], mv.get("date", ""), mv.get("score", 0), mv.get("title", ""), mv.get("link", "")])
        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename=battlecard_{safe_slug}.csv"}
        )
    if format == "markdown":
        lines = [
            f"# ExtrovertNerd Battlecard: {bc['entity']}",
            f"- **Signals Indexed:** {bc['signal_count']} | **Avg Score:** {bc['avg_virality_score']}/100",
            f"- **Key Metrics:** {', '.join(bc.get('key_metrics', []))}",
            "",
            "## Recent Moves",
        ]
        for mv in bc.get("recent_moves", []):
            lines.append(f"- [{mv.get('date', '')}] ({mv.get('score', 0)}/100) [{mv.get('title', '')}]({mv.get('link', '')})")
        return Response(
            content="\n".join(lines),
            media_type="text/markdown",
            headers={"Content-Disposition": f"attachment; filename=battlecard_{safe_slug}.md"}
        )
    return bc


@app.get("/api/v1/brief", tags=["Institutional Intelligence"])
def get_cross_story_brief_api(
    topic: str = Query(..., min_length=2, description="Topic to synthesize across stories"),
    limit: int = Query(6, ge=1, le=20),
    auth: Dict[str, Any] = Depends(authenticate_api_key)
):
    """(Pro/Enterprise) Synthesizes multiple matching stories into a single cross-story research brief."""
    if auth.get("tier") not in ("pro", "ultra", "vip", "enterprise", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Pro tier API key required for Cross-Story Briefs.")
    from platforms.telegram_pro.terminal_features import generate_cross_story_brief
    return generate_cross_story_brief(topic, limit=limit)


# ============================================================
#  3. TEMPORAL STORY ARCS & SAGAS
# ============================================================
@app.get("/api/v1/arcs", tags=["Story Arcs & Sagas"])
def list_story_arcs(
    limit: int = Query(10, ge=1, le=50, description="Maximum number of active arcs to return"),
    auth: Dict[str, Any] = Depends(authenticate_api_key)
):
    """Lists ongoing multi-day narrative arcs tracking tech sagas chronologically."""
    arcs = list_recent_arcs(limit=limit)
    return {
        "count": len(arcs),
        "arcs": arcs
    }


@app.get("/api/v1/arcs/{arc_id}", tags=["Story Arcs & Sagas"])
def get_arc_detail(
    arc_id: str,
    auth: Dict[str, Any] = Depends(authenticate_api_key)
):
    """Returns deep chronological chapter milestones and timeline history for a specific story arc."""
    arc = get_story_arc(arc_id)
    if not arc:
        raise HTTPException(status_code=404, detail=f"Story arc with ID '{arc_id}' not found.")
    return arc


# ============================================================
#  4. SPECIALIZED INSTITUTIONAL METRICS FEEDS
# ============================================================
@app.get("/api/v1/metrics/funding", tags=["Institutional Intelligence"])
def get_funding_deals(
    limit: int = Query(20, ge=1, le=100),
    auth: Dict[str, Any] = Depends(authenticate_api_key)
):
    """
    Specialized Investor Feed: Returns stories with extracted funding rounds,
    valuations, and M&A deals (matches $, €, £, million, billion).
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM stories
        WHERE (metrics LIKE '%$%' OR metrics LIKE '%€%' OR metrics LIKE '%£%' OR metrics LIKE '%billion%' OR metrics LIKE '%million%')
        ORDER BY harvested_at DESC, virality_score DESC LIMIT ?
    """, (limit,))
    rows = [serialize_story_row(r) for r in cursor.fetchall()]
    conn.close()

    return {
        "feed": "venture_funding_and_ma",
        "count": len(rows),
        "deals": rows
    }


@app.get("/api/v1/metrics/security", tags=["Institutional Intelligence"])
def get_security_cves(
    limit: int = Query(20, ge=1, le=100),
    auth: Dict[str, Any] = Depends(authenticate_api_key)
):
    """
    Specialized Cybersecurity Feed: Returns stories with verified CVE IDs,
    CVSS severity scores, and critical zero-day advisories.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM stories
        WHERE (metrics LIKE '%CVE-%' OR metrics LIKE '%CVSS%' OR category LIKE '%Cybersecurity%')
        ORDER BY harvested_at DESC, virality_score DESC LIMIT ?
    """, (limit,))
    rows = [serialize_story_row(r) for r in cursor.fetchall()]
    conn.close()

    return {
        "feed": "cybersecurity_cve_advisories",
        "count": len(rows),
        "advisories": rows
    }


@app.get("/api/v1/velocity", tags=["Institutional Intelligence"])
def get_velocity_radar(
    limit: int = Query(15, ge=1, le=50),
    auth: Dict[str, Any] = Depends(authenticate_api_key)
):
    """
    Pre-Viral Momentum Radar: Returns developer & researcher keywords
    exhibiting exponential acceleration ratios before mainstream media saturation.
    """
    trends = compute_trend_velocity(hours_recent=48)
    alerts = get_pre_viral_alerts(limit=5)
    return {
        "pre_viral_surges": alerts,
        "accelerating_topics": trends[:limit]
    }


@app.get("/api/v1/verticals/ai-economics", tags=["Institutional Intelligence"])
def get_ai_economics_vertical(
    limit: int = Query(20, ge=1, le=50),
    auth: Dict[str, Any] = Depends(authenticate_api_key)
):
    """(Pro/Enterprise) Specialized vertical feed for AI compute, inference economics, and capex."""
    if auth.get("tier") not in ("pro", "ultra", "vip", "enterprise", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Pro or Enterprise tier required.")
    conn = get_db_connection()
    rows = conn.execute("""
        SELECT * FROM stories
        WHERE (category LIKE '%AI%' OR title LIKE '%GPU%' OR title LIKE '%inference%' OR title LIKE '%compute%' OR summary LIKE '%tokens/sec%')
        ORDER BY virality_score DESC, harvested_at DESC LIMIT ?
    """, (limit,)).fetchall()
    conn.close()
    return {"vertical": "ai_economics", "count": len(rows), "stories": [serialize_story_row(r) for r in rows]}


@app.get("/api/v1/verticals/zero-day-radar", tags=["Institutional Intelligence"])
def get_zero_day_vertical(
    limit: int = Query(20, ge=1, le=50),
    auth: Dict[str, Any] = Depends(authenticate_api_key)
):
    """(Pro/Enterprise) Specialized vertical feed for critical CVEs, CVSS 9.0+, and zero-day exploits."""
    if auth.get("tier") not in ("pro", "ultra", "vip", "enterprise", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Pro or Enterprise tier required.")
    conn = get_db_connection()
    rows = conn.execute("""
        SELECT * FROM stories
        WHERE (category LIKE '%SECURITY%' OR category LIKE '%Cybersecurity%' OR metrics LIKE '%CVE-%' OR metrics LIKE '%CVSS%')
        ORDER BY virality_score DESC, harvested_at DESC LIMIT ?
    """, (limit,)).fetchall()
    conn.close()
    return {"vertical": "zero_day_radar", "count": len(rows), "stories": [serialize_story_row(r) for r in rows]}


# ============================================================
#  5. AI AGENT TOOL CALLING & MCP SPECIFICATION
# ============================================================
@app.get("/mcp/tools", tags=["AI Agents & MCP"], include_in_schema=False)
@app.get("/api/v1/mcp/tools", tags=["AI Agents & MCP"])
def get_mcp_tool_schema():
    """
    Returns standard Model Context Protocol (MCP) and OpenAI function schemas.
    Allows Claude Desktop, ChatGPT, LangChain, and autonomous agents to invoke this API as a tool.
    """
    return {
        "tools": [
            {
                "name": "get_breaking_tech_radar",
                "description": "Fetches the top ranked technology and AI developments with extracted metrics, quotes, and impact analysis.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "limit": {"type": "integer", "description": "Number of stories to return (1-25)", "default": 10},
                        "domain": {"type": "string", "description": "Category filter (AI & Innovation, Cybersecurity, Silicon, CleanTech, Space)"}
                    }
                }
            },
            {
                "name": "search_tech_vault",
                "description": "Full-text semantic search across 700+ verified technology breakthroughs, research papers, and executive moves.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Keyword, entity, or topic to search for"}
                    },
                    "required": ["query"]
                }
            },
            {
                "name": "get_story_arc_timeline",
                "description": "Retrieves the chronological historical milestones and chapters for an evolving tech saga (e.g. Nvidia White House, OpenAI copyright).",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "arc_id": {"type": "string", "description": "Unique identifier of the story arc"}
                    },
                    "required": ["arc_id"]
                }
            },
            {
                "name": "get_funding_and_cve_metrics",
                "description": "Pulls specialized quantitative metrics: venture funding deals ($) or verified cybersecurity CVE vulnerabilities.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "type": {"type": "string", "enum": ["funding", "security"], "description": "Type of metrics to retrieve"}
                    },
                    "required": ["type"]
                }
            }
        ]
    }


@app.post("/mcp", tags=["AI Agents & MCP"])
@app.post("/api/v1/mcp", tags=["AI Agents & MCP"], include_in_schema=False)
def mcp_jsonrpc_endpoint(
    payload: Dict[str, Any],
    request: Request,
    auth: Dict[str, Any] = Depends(authenticate_api_key)
):
    """Live JSON-RPC 2.0 MCP Server supporting initialize, tools/list, and tools/call."""
    _check_endpoint_rate_limit(f"mcp:{_get_client_ip(request)}", max_calls=30, window_seconds=60)
    rpc_id = payload.get("id")
    method = str(payload.get("method", ""))
    params = payload.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "serverInfo": {"name": "extrovertnerd-intelligence", "version": "2.6.0"},
                "capabilities": {"tools": {}}
            }
        }

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rpc_id, "result": get_mcp_tool_schema()}

    if method == "tools/call":
        tool_name = str(params.get("name", ""))
        args = params.get("arguments") or {}
        if tool_name == "get_breaking_tech_radar":
            res_data = get_top_stories(limit=int(args.get("limit", 10)), domain=args.get("domain"), min_score=50, auth=auth)
        elif tool_name == "search_tech_vault":
            res_data = search_stories(request=request, q=str(args.get("query", "")), limit=10, auth=auth)
        elif tool_name == "get_story_arc_timeline":
            res_data = get_arc_detail(arc_id=str(args.get("arc_id", "")), auth=auth)
        elif tool_name == "get_funding_and_cve_metrics":
            m_type = str(args.get("type", "funding")).lower()
            res_data = get_security_cves(limit=15, auth=auth) if m_type == "security" else get_funding_deals(limit=15, auth=auth)
        else:
            return {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32601, "message": f"Unknown tool: {tool_name}"}}

        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {
                "content": [{"type": "text", "text": json.dumps(res_data, indent=2)}]
            }
        }

    return {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32601, "message": f"Unsupported method: {method}"}}


@app.get("/api/v1/webhooks", tags=["Developer Webhooks"])
def get_developer_webhooks(auth: Dict[str, Any] = Depends(authenticate_api_key)):
    """Lists outbound HMAC-signed webhooks registered by the caller."""
    if auth.get("tier") not in ("pro", "ultra", "vip", "enterprise", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Pro or Enterprise API key required for webhooks.")
    return {"webhooks": list_webhooks(str(auth.get("owner", "")))}


@app.post("/api/v1/webhooks", tags=["Developer Webhooks"])
def create_developer_webhook(payload: Dict[str, Any], auth: Dict[str, Any] = Depends(authenticate_api_key)):
    """Registers a new outbound HMAC-SHA256 webhook for high-signal tech intelligence events."""
    if auth.get("tier") not in ("pro", "ultra", "vip", "enterprise", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Pro or Enterprise API key required for webhooks.")
    url = str(payload.get("url", "")).strip()
    event_filter = str(payload.get("event_filter", "ALL"))
    min_score = int(payload.get("min_score", 75))
    try:
        return register_webhook(
            owner=str(auth.get("owner", "")),
            url=url,
            event_filter=event_filter,
            min_score=min_score
        )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@app.delete("/api/v1/webhooks/{webhook_id}", tags=["Developer Webhooks"])
def remove_developer_webhook(webhook_id: int, auth: Dict[str, Any] = Depends(authenticate_api_key)):
    """Deletes an outbound webhook owned by the caller."""
    if auth.get("tier") not in ("pro", "ultra", "vip", "enterprise", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Pro or Enterprise API key required for webhooks.")
    deleted = delete_webhook(str(auth.get("owner", "")), webhook_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Webhook not found.")
    return {"status": "deleted", "id": webhook_id}


# ============================================================
#  6. ADMIN OPERATIONS & BACKGROUND PIPELINE TRIGGER
# ============================================================
def _run_background_pipeline(genre: str):
    """Worker task executed in the background by FastAPI."""
    try:
        from pipeline import run as run_pipeline
        run_pipeline(target_genre=genre)
    except Exception as e:
        print(f"[-] Background pipeline execution failed: {e}")


@app.post("/api/v1/pipeline/run", tags=["Admin & Operations"])
def trigger_pipeline_run(
    background_tasks: BackgroundTasks,
    genre: str = Query("ALL", description="Target genre/domain to harvest"),
    auth: Dict[str, Any] = Depends(authenticate_api_key)
):
    """
    (Admin Only) Triggers on-demand autonomous ingestion and platform asset generation.
    Executes in the background without blocking the HTTP connection.
    """
    if not is_admin_configured() or auth.get("tier") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin credentials required to trigger background pipeline execution."
        )

    task_id = f"task_{int(datetime.now(timezone.utc).timestamp())}"
    background_tasks.add_task(_run_background_pipeline, genre)

    return {
        "status": "queued",
        "task_id": task_id,
        "genre": genre,
        "queued_at": datetime.now(timezone.utc).isoformat(),
        "message": "Pipeline execution started in background."
    }


# ============================================================
#  6.5 NEWSLETTER SUBSCRIBERS
# ============================================================
@app.post("/api/v1/newsletter/subscribe", tags=["Newsletter & Subscribers"])
def newsletter_subscribe(payload: Dict[str, Any], request: Request):
    """Collects reader email subscriptions with cadence (daily/weekly) and vertical preferences."""
    email = str(payload.get("email", "")).strip()
    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="Invalid email address.")
    client_ip = _get_client_ip(request)
    _check_endpoint_rate_limit(f"nl_sub:{client_ip}", max_calls=15, window_seconds=60)
    requested_cadence = str(payload.get("cadence", "weekly")).strip().lower()
    if requested_cadence not in ("daily", "weekly"):
        requested_cadence = "weekly"
    is_paid = bool(_is_pro_request(request))
    cadence = requested_cadence if is_paid else "weekly"
    topics = payload.get("topics") or ["ALL"]
    if isinstance(topics, str):
        topics = [topics]
    from vault import save_subscriber
    success = save_subscriber(email, cadence=cadence, topics=topics)
    if success:
        msg = (
            "Subscribed to Weekly recap (Daily brief requires Pro or Ultra)."
            if (requested_cadence == "daily" and not is_paid)
            else f"Successfully subscribed to {cadence} intelligence brief."
        )
        return {
            "status": "subscribed",
            "email": email,
            "cadence": cadence,
            "topics": topics,
            "message": msg
        }
    else:
        raise HTTPException(status_code=500, detail="Subscription failed.")


# ============================================================
#  6.6 STRIPE SAAS BILLING & SUBSCRIPTION ACTIVATION ($29/MO)
# ============================================================
@app.post("/api/v1/billing/checkout", tags=["Billing & Subscriptions"])
def create_stripe_checkout(payload: Dict[str, Any], request: Request):
    """Creates a Stripe Checkout Session for ExtrovertNerd Pro ($29/mo)."""
    _check_endpoint_rate_limit(f"checkout:{_get_client_ip(request)}", max_calls=10, window_seconds=300)
    email = str(payload.get("email", "")).strip()
    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="Valid subscriber email is required.")

    telegram_user_id = payload.get("telegram_user_id")
    base_url = _resolve_public_base_url(request)
    success_url = _validate_portal_redirect_url(payload.get("success_url"), f"{base_url}/?checkout=success", request)
    cancel_url = _validate_portal_redirect_url(payload.get("cancel_url"), f"{base_url}/?checkout=cancelled", request)

    stripe_key = os.getenv("STRIPE_SECRET_KEY", "").strip()
    if not stripe_key:
        return {
            "status": "sandbox_offline",
            "has_credentials": False,
            "checkout_url": None,
            "message": "Stripe credentials not configured (STRIPE_SECRET_KEY). Sandbox mode active."
        }

    plan = str(payload.get("plan") or "pro").strip().lower()
    if plan not in ("pro", "ultra"):
        plan = "pro"
    unit_amount = 7900 if plan == "ultra" else 2900
    product_name = "ExtrovertNerd Tech Intelligence Ultra" if plan == "ultra" else "ExtrovertNerd Tech Intelligence Pro"
    product_desc = (
        "Everything in Pro plus Telegram VIP Master Channel, Bespoke Signal Pager, Personal API Key, MCP & Webhooks."
        if plan == "ultra"
        else "Unlimited 2-page PDF dossiers, Battlecards, Deal Flow, Security Briefs, and Custom Watchlists."
    )

    stripe.api_key = stripe_key
    price_id = os.getenv("STRIPE_ULTRA_PRICE_ID" if plan == "ultra" else "STRIPE_PRICE_ID", "").strip()
    if price_id:
        line_items = [{"price": price_id, "quantity": 1}]
    else:
        line_items = [{
            "price_data": {
                "currency": "usd",
                "product_data": {
                    "name": product_name,
                    "description": product_desc
                },
                "unit_amount": unit_amount,
                "recurring": {"interval": "month"}
            },
            "quantity": 1
        }]

    acq_source = str(payload.get("acquisition_source") or "web").strip().lower()[:40]
    metadata = {"email": email, "tier": plan, "acquisition_source": acq_source}
    if telegram_user_id is not None:
        metadata["telegram_user_id"] = str(telegram_user_id)

    try:
        session = stripe.checkout.Session.create(
            mode="subscription",
            customer_email=email,
            line_items=line_items,
            success_url=success_url,
            cancel_url=cancel_url,
            client_reference_id=str(telegram_user_id) if telegram_user_id is not None else email,
            metadata=metadata
        )
        return {
            "status": "created",
            "has_credentials": True,
            "session_id": session.id,
            "checkout_url": session.url
        }
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Stripe checkout error: {str(e)}")


@app.post("/api/v1/telegram/webhook", tags=["Telegram Bot"])
async def telegram_webhook(request: Request):
    """Receives and processes incoming Telegram user actions (button taps, slash commands, callbacks)."""
    expected_secret = _get_telegram_webhook_secret()
    if not expected_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="TELEGRAM_WEBHOOK_SECRET is not configured."
        )
    provided_secret = (request.headers.get("x-telegram-bot-api-secret-token") or "").strip()
    if not provided_secret or not hmac.compare_digest(provided_secret, expected_secret):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid Telegram webhook secret token.")
    try:
        payload = await request.json()
        from bot_service import process_telegram_update
        process_telegram_update(payload)
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.get("/api/v1/telegram/bot-info", tags=["Telegram Bot"])
def telegram_bot_info(auth: Dict[str, Any] = Depends(authenticate_api_key)):
    """(Admin Only) Returns live diagnostic telemetry from Telegram Bot API (getMe, getWebhookInfo, runtime state)."""
    if not is_admin_configured() or auth.get("tier") != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin privileges required.")
    from bot_service import get_bot_token, get_api_base, get_bot_runtime_state
    token = get_bot_token()
    if not token:
        return {"ok": False, "error": "TELEGRAM_BOT_TOKEN is not configured in environment."}

    get_me = {}
    webhook_info = {}
    try:
        r_me = requests.get(f"{get_api_base()}/getMe", timeout=6)
        if r_me.status_code == 200:
            get_me = r_me.json().get("result", {})
    except Exception as e:
        get_me = {"error": str(e)}

    try:
        r_wh = requests.get(f"{get_api_base()}/getWebhookInfo", timeout=6)
        if r_wh.status_code == 200:
            webhook_info = r_wh.json().get("result", {})
    except Exception as e:
        webhook_info = {"error": str(e)}

    return {
        "ok": True,
        "token_configured": bool(token),
        "bot_details": get_me,
        "webhook_details": webhook_info,
        "runtime_state": get_bot_runtime_state()
    }


_LAST_PIPELINE_TRIGGER_TS: float = 0.0


@app.post("/api/v1/telegram/elevate", tags=["Telegram Bot"])
def elevate_telegram_user(
    user_id: Optional[int] = None,
    tier: str = "pro",
    duration_days: int = 365,
    auth: Dict[str, Any] = Depends(authenticate_api_key),
):
    """(Admin Only) Elevates a user to Pro/VIP tier for administrative provisioning."""
    if not is_admin_configured() or auth.get("tier") != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin privileges required.")
    if not user_id:
        raise HTTPException(status_code=400, detail="Query parameter user_id is required.")
    clean_tier = str(tier or "pro").strip().lower()
    if clean_tier not in ("free", "pro", "ultra", "vip"):
        raise HTTPException(status_code=400, detail="Invalid tier. Must be one of: free, pro, ultra, vip.")
    safe_days = max(1, min(3650, int(duration_days)))
    from platforms.telegram_pro.subscription_engine import set_user_subscription
    sub = set_user_subscription(int(user_id), tier=clean_tier, duration_days=safe_days)
    return {"ok": True, "subscription": sub}


@app.post("/api/v1/pipeline/trigger", tags=["Autonomous Pipeline"])
def trigger_autonomous_pipeline(
    background_tasks: BackgroundTasks,
    force: bool = False,
    auth: Dict[str, Any] = Depends(authenticate_api_key),
):
    """(Admin Only) Triggers an immediate autonomous intelligence ingestion, refinement, and Telegram dispatch cycle."""
    global _LAST_PIPELINE_TRIGGER_TS
    if not is_admin_configured() or auth.get("tier") != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin privileges required.")
    now_ts = time.time()
    if not force and (now_ts - _LAST_PIPELINE_TRIGGER_TS) < 60.0:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Pipeline recently triggered; wait 60s.")
    _LAST_PIPELINE_TRIGGER_TS = now_ts

    def _run_job():
        try:
            from autonomous_engine import run_autonomous_cycle, check_and_dispatch_scheduled_editions
            print("[PIPELINE TRIGGER] Executing requested autonomous cycle...")
            run_autonomous_cycle(genre="ALL", dry_run=False)
            print("[PIPELINE TRIGGER] Checking scheduled edition dispatches...")
            check_and_dispatch_scheduled_editions(dry_run=False, force=force)
        except Exception as e:
            print(f"[PIPELINE TRIGGER ERROR] {e}")

    background_tasks.add_task(_run_job)
    return {
        "status": "triggered",
        "message": "Autonomous intelligence pipeline and scheduled edition check initiated in background.",
        "timestamp": datetime.now(timezone.utc).isoformat()
    }


@app.post("/api/v1/billing/webhook", tags=["Billing & Subscriptions"])
async def stripe_webhook(request: Request):
    """Handles signed Stripe webhook events idempotently, checking status and revoking access + API keys."""
    raw_body = await request.body()
    sig_header = request.headers.get("stripe-signature", "")
    webhook_secret = os.getenv("STRIPE_WEBHOOK_SECRET", "").strip()
    if not webhook_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="STRIPE_WEBHOOK_SECRET must be configured."
        )

    try:
        event_obj = stripe.Webhook.construct_event(raw_body, sig_header, webhook_secret)
        if hasattr(event_obj, "to_dict_recursive"):
            event = event_obj.to_dict_recursive()
        elif hasattr(event_obj, "to_dict"):
            event = event_obj.to_dict()
        else:
            event = dict(event_obj)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid Stripe webhook signature: {str(e)}")

    event_type = str(event.get("type") or "")
    event_id = str(event.get("id") or "").strip()
    if event_id and not record_stripe_event_if_new(event_id, event_type):
        return {"status": "already_processed", "event_id": event_id, "event_type": event_type}

    obj = (event.get("data") or {}).get("object") or {}
    metadata = obj.get("metadata") or {}
    tg_raw = metadata.get("telegram_user_id") or obj.get("client_reference_id")
    tg_uid = int(tg_raw) if tg_raw and str(tg_raw).isdigit() else None
    customer_details = obj.get("customer_details") or {}
    billing_details = obj.get("billing_details") or {}
    email = (
        metadata.get("email")
        or obj.get("customer_email")
        or customer_details.get("email")
        or obj.get("receipt_email")
        or billing_details.get("email")
        or ""
    ).strip().lower()
    customer_id = str(obj.get("customer") or "").strip()
    subscription_id = str(obj.get("subscription") or obj.get("id") or "").strip()

    _REVOCATION_SUB_STATUSES = ("canceled", "cancelled", "unpaid", "past_due", "incomplete_expired", "paused")

    if event_type in ("customer.subscription.deleted", "customer.subscription.paused", "invoice.payment_failed", "charge.dispute.created"):
        reason = {
            "customer.subscription.deleted": "cancelled",
            "customer.subscription.paused": "paused",
            "invoice.payment_failed": "unpaid",
            "charge.dispute.created": "disputed",
        }[event_type]
        rev = revoke_stripe_subscription(stripe_customer_id=customer_id, email=email, telegram_user_id=tg_uid, reason=reason)
        return {"status": "processed", "event_type": event_type, "revoked": True, **rev}

    if event_type == "charge.refunded":
        amount_refunded = int(obj.get("amount_refunded") or 0)
        is_refunded = obj.get("refunded")
        if is_refunded is False and amount_refunded <= 0:
            return {"status": "ignored", "event_type": event_type}
        rev = revoke_stripe_subscription(stripe_customer_id=customer_id, email=email, telegram_user_id=tg_uid, reason="refunded")
        return {"status": "processed", "event_type": event_type, "revoked": True, **rev}

    if event_type == "customer.subscription.updated":
        sub_status = str(obj.get("status") or "").strip().lower()
        if sub_status in _REVOCATION_SUB_STATUSES:
            rev = revoke_stripe_subscription(stripe_customer_id=customer_id, email=email, telegram_user_id=tg_uid, reason=sub_status)
            return {"status": "processed", "event_type": event_type, "revoked": True, **rev}
        if sub_status not in ("active", "trialing"):
            return {"status": "ignored", "event_type": event_type, "subscription_status": sub_status}

    if event_type == "checkout.session.completed":
        pay_status = str(obj.get("payment_status") or "").strip().lower()
        if pay_status and pay_status not in ("paid", "no_payment_required"):
            return {"status": "ignored", "event_type": event_type, "payment_status": pay_status}

    if event_type == "invoice.paid":
        inv_status = str(obj.get("status") or "").strip().lower()
        if obj.get("paid") is False or (inv_status and inv_status != "paid"):
            return {"status": "ignored", "event_type": event_type, "invoice_status": inv_status}

    if event_type in ("checkout.session.completed", "invoice.paid", "customer.subscription.updated"):
        if email or tg_uid or customer_id:
            if not email and customer_id:
                existing = get_subscription_by_email_or_customer(stripe_customer_id=customer_id)
                if existing and existing.get("user_id"):
                    tg_uid = tg_uid or int(existing["user_id"])
            if email or tg_uid:
                acq_source = str(metadata.get("acquisition_source") or "direct")
                plan_tier = str(metadata.get("tier") or "pro").strip().lower()
                sub = activate_stripe_subscription(
                    user_id=tg_uid,
                    email=email,
                    stripe_customer_id=customer_id,
                    stripe_subscription_id=subscription_id,
                    duration_days=30,
                    acquisition_source=acq_source,
                    tier=plan_tier
                )
                vip_info = {"provisioned": False}
                if tg_uid and event_type == "checkout.session.completed" and sub.get("is_ultra"):
                    vip_info = provision_vip_telegram_access(tg_uid)
                return {
                    "status": "processed",
                    "event_type": event_type,
                    "tier": sub.get("tier"),
                    "user_id": sub.get("user_id"),
                    "vip_provisioned": vip_info.get("provisioned", False)
                }

    return {"status": "ignored", "event_type": event_type}


@app.get("/api/v1/billing/status", tags=["Billing & Subscriptions"])
def billing_status(
    request: Request,
    telegram_user_id: Optional[int] = Query(None),
    email: Optional[str] = Query(None)
):
    """Returns active subscription tier for the authenticated subscriber or Admin caller."""
    sess = _get_portal_session(request)
    api_key = request.headers.get("x-api-key") or request.query_params.get("api_key")
    quota = get_key_quota_info(api_key, client_ip=_get_client_ip(request)) if api_key else None
    is_admin = bool(quota and quota.get("tier") == "admin")

    if not sess and not is_admin:
        raise HTTPException(status_code=401, detail="Authenticated portal session or Admin API key required.")

    if is_admin:
        if telegram_user_id is not None:
            return get_user_subscription(telegram_user_id)
        if email:
            sub = get_subscription_by_email_or_customer(email=email)
            if sub:
                return sub
        raise HTTPException(status_code=400, detail="Provide telegram_user_id or email.")

    sub = get_subscription_by_email_or_customer(email=sess["email"])
    return sub or {"tier": "free", "is_pro": False}


@app.post("/api/v1/billing/portal", tags=["Billing & Subscriptions"])
def create_billing_portal(request: Request, payload: Optional[Dict[str, Any]] = None):
    """Creates a Stripe Customer Billing Portal session for the authenticated subscriber."""
    _verify_csrf_origin(request)
    body = payload or {}
    sess = _get_portal_session(request)
    if not sess:
        raise HTTPException(status_code=401, detail="Authenticated portal session required.")
    email = str(sess.get("email", "")).strip().lower()

    stripe_key = os.getenv("STRIPE_SECRET_KEY", "").strip()
    if not stripe_key:
        return {
            "status": "sandbox_offline",
            "has_credentials": False,
            "portal_url": None,
            "message": "Stripe credentials not configured (STRIPE_SECRET_KEY). Sandbox mode active."
        }

    conn = get_db_connection()
    row = conn.execute(
        "SELECT stripe_customer_id FROM user_subscriptions WHERE LOWER(username) = ? AND stripe_customer_id IS NOT NULL AND stripe_customer_id != '' LIMIT 1",
        (email,)
    ).fetchone()
    conn.close()

    if not row or not row[0]:
        raise HTTPException(status_code=404, detail="No Stripe customer record found for this subscriber.")

    stripe.api_key = stripe_key
    base_url = _resolve_public_base_url(request)
    return_url = _validate_portal_redirect_url(body.get("return_url"), f"{base_url}/", request)
    try:
        portal = stripe.billing_portal.Session.create(
            customer=row[0],
            return_url=return_url
        )
        return {"status": "created", "has_credentials": True, "portal_url": portal.url}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Stripe billing portal error: {str(e)}")


# ============================================================
#  6.7 SUBSCRIBER MAGIC-LINK AUTH & PORTAL SELF-SERVICE
# ============================================================
@app.post("/api/v1/auth/magic-link", tags=["Portal Auth & Self-Service"])
def request_magic_link(payload: Dict[str, str], request: Request):
    """Generates a 15-minute passwordless magic link for subscriber portal sign-in."""
    email = str(payload.get("email", "")).strip().lower()
    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="Valid email address is required.")

    client_ip = _get_client_ip(request)
    _check_endpoint_rate_limit(f"magic:{client_ip}", max_calls=10, window_seconds=60)
    _check_endpoint_rate_limit(f"magic_email:{email}", max_calls=5, window_seconds=300)

    token = _sign_token({
        "type": "magic",
        "email": email,
        "jti": secrets.token_hex(16),
        "exp": int(time.time()) + 900
    })
    base_url = _resolve_public_base_url(request)
    magic_url = f"{base_url}/api/v1/auth/verify?token={token}"

    dispatched = False
    try:
        from platforms.newsletter.dispatcher import dispatch_newsletter_edition
        safe_magic = html_lib.escape(magic_url, quote=True)
        nl_res = dispatch_newsletter_edition(
            subject="ExtrovertNerd Portal Sign-In Link",
            html_content=f"<p>Sign in to the ExtrovertNerd Tech Intelligence Portal:</p><p><a href='{safe_magic}'>{safe_magic}</a></p><p>Link expires in 15 minutes.</p>",
            markdown_content=f"Sign in to ExtrovertNerd Tech Intelligence: {magic_url}",
            recipients=[email],
            transactional_only=True,
        )
        dispatched = nl_res.get("status") in ("published", "published_webhook")
    except Exception:
        dispatched = False

    resp: Dict[str, Any] = {
        "status": "sent" if dispatched else "ready_offline",
        "email": email,
        "dispatched_email": dispatched
    }
    allow_dev_link = os.getenv("ALLOW_DEV_MAGIC_LINK", "false").lower() == "true"
    if allow_dev_link and os.getenv("ENV", "dev").lower() != "production":
        resp["magic_link"] = magic_url
    return resp


@app.get("/api/v1/auth/verify", tags=["Portal Auth & Self-Service"])
def verify_magic_link(token: str, request: Request):
    """Verifies a single-use magic-link token and sets an HttpOnly session cookie."""
    data = _verify_token(token)
    if not data or data.get("type") != "magic" or not data.get("email"):
        raise HTTPException(status_code=401, detail="Invalid or expired magic link.")
    if not _consume_magic_jti(str(data.get("jti", "")), int(data.get("exp", 0))):
        raise HTTPException(status_code=401, detail="Magic link already used or expired.")

    email = data["email"]
    try:
        conn = get_db_connection()
        exists = conn.execute("SELECT 1 FROM subscribers WHERE LOWER(email) = ? LIMIT 1", (email.lower(),)).fetchone()
        conn.close()
        if not exists:
            from vault import save_subscriber
            save_subscriber(email, cadence="weekly", topics=["ALL"])
    except Exception:
        pass
    session_token = _sign_token({
        "type": "session",
        "email": email,
        "jti": secrets.token_hex(16),
        "exp": int(time.time()) + 86400 * 7,
    })
    if "application/json" in request.headers.get("accept", ""):
        res = JSONResponse({"status": "authenticated", "email": email})
    else:
        res = RedirectResponse(url="/?auth=ok", status_code=302)
    is_https = (
        request.url.scheme == "https"
        or (request.headers.get("x-forwarded-proto") or "").strip().lower() == "https"
        or os.getenv("ENV", "dev").lower() == "production"
    )
    res.set_cookie(
        key="en_session",
        value=session_token,
        httponly=True,
        secure=is_https,
        samesite="lax",
        max_age=86400 * 7
    )
    return res


@app.get("/api/v1/auth/me", tags=["Portal Auth & Self-Service"])
def get_current_subscriber(request: Request):
    """Returns current authenticated subscriber profile and tier."""
    sess = _get_portal_session(request)
    if not sess:
        return {"authenticated": False, "tier": "free", "is_pro": False, "is_ultra": False}
    email = sess["email"]
    sub = get_subscription_by_email_or_customer(email=email) or {"tier": "free", "is_pro": False, "is_ultra": False}
    return {
        "authenticated": True,
        "email": email,
        "user_id": sub.get("user_id") or derive_web_user_id(email),
        "tier": sub.get("tier", "free"),
        "is_pro": bool(sub.get("is_pro", False)),
        "is_ultra": bool(sub.get("is_ultra", False)),
        "expires_at": sub.get("expires_at")
    }


@app.post("/api/v1/auth/logout", tags=["Portal Auth & Self-Service"])
def logout_subscriber(request: Request):
    _verify_csrf_origin(request)
    token = request.cookies.get("en_session", "")
    data = _verify_token(token)
    if data and data.get("type") == "session" and data.get("jti"):
        _consume_magic_jti(str(data["jti"]), int(data.get("exp") or int(time.time()) + 86400))
    res = JSONResponse({"status": "logged_out"})
    res.delete_cookie("en_session")
    return res


@app.get("/api/v1/portal/pager", tags=["Portal Auth & Self-Service"])
def get_portal_pager(request: Request):
    """Returns Bespoke Signal Pager thresholds for the signed-in Ultra subscriber."""
    sess = _get_portal_session(request)
    if not sess:
        raise HTTPException(status_code=401, detail="Portal session required.")
    sub = get_subscription_by_email_or_customer(email=sess["email"])
    if not sub or not sub.get("is_ultra"):
        raise HTTPException(status_code=403, detail="Ultra plan ($79/mo) required for Bespoke Signal Pager.")
    uid = int(sub["user_id"])
    return get_user_pager_filters(uid)


@app.post("/api/v1/portal/pager", tags=["Portal Auth & Self-Service"])
def update_portal_pager(payload: Dict[str, Any], request: Request):
    """Updates Bespoke Signal Pager thresholds for the signed-in Ultra subscriber."""
    _verify_csrf_origin(request)
    sess = _get_portal_session(request)
    if not sess:
        raise HTTPException(status_code=401, detail="Portal session required.")
    sub = get_subscription_by_email_or_customer(email=sess["email"])
    if not sub or not sub.get("is_ultra"):
        raise HTTPException(status_code=403, detail="Ultra plan ($79/mo) required for Bespoke Signal Pager.")
    uid = int(sub["user_id"])
    init_pager_db()
    min_deal = int(payload.get("min_deal_millions", payload.get("deal_floor_millions", 50)))
    min_cvss = float(payload.get("min_cvss", payload.get("cvss_min", 9.0)))
    frontier_ai = 1 if payload.get("frontier_ai_only", True) else 0
    space_trials = 1 if payload.get("space_trials_only", True) else 0
    pager_active = 1 if payload.get("pager_active", payload.get("enabled", True)) else 0
    conn = get_db_connection()
    conn.execute("""
        INSERT INTO user_pager_filters (user_id, min_deal_millions, min_cvss, frontier_ai_only, space_trials_only, pager_active, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            min_deal_millions = excluded.min_deal_millions,
            min_cvss = excluded.min_cvss,
            frontier_ai_only = excluded.frontier_ai_only,
            space_trials_only = excluded.space_trials_only,
            pager_active = excluded.pager_active,
            updated_at = excluded.updated_at
    """, (uid, min_deal, min_cvss, frontier_ai, space_trials, pager_active, datetime.now(timezone.utc).isoformat()))
    conn.commit()
    conn.close()
    return get_user_pager_filters(uid)


@app.post("/api/v1/portal/api-key", tags=["Portal Auth & Self-Service"])
def provision_portal_api_key(request: Request, payload: Optional[Dict[str, Any]] = None):
    """Retrieves or rotates a personal Ultra API key for the signed-in Ultra subscriber."""
    _verify_csrf_origin(request)
    sess = _get_portal_session(request)
    if not sess:
        raise HTTPException(status_code=401, detail="Portal session required.")
    sub = get_subscription_by_email_or_customer(email=sess["email"])
    if not sub or not sub.get("is_ultra"):
        raise HTTPException(status_code=403, detail="Ultra plan ($79/mo) required for personal API keys.")
    rotate = bool((payload or {}).get("rotate", False))
    return get_or_create_user_api_key(owner=sess["email"], tier="ultra", rotate=rotate)


@app.post("/api/v1/portal/telegram-link-code", tags=["Portal Auth & Self-Service"])
def create_portal_telegram_link_code(request: Request):
    """Generates a single-use high-entropy code to securely link a Telegram account to this Ultra email."""
    _verify_csrf_origin(request)
    sess = _get_portal_session(request)
    if not sess:
        raise HTTPException(status_code=401, detail="Portal session required.")
    sub = get_subscription_by_email_or_customer(email=sess["email"])
    if not sub or not sub.get("is_ultra"):
        raise HTTPException(status_code=403, detail="Ultra plan ($79/mo) required for Telegram VIP linking.")
    code = generate_telegram_link_code(sess["email"])
    return {
        "email": sess["email"],
        "code": code,
        "expires_in_seconds": LINK_CODE_TTL_SECONDS,
        "instruction": f"/link_email {sess['email']} {code}"
    }


def _ensure_bookmarks_table(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS user_bookmarks (
            user_id INTEGER,
            story_id TEXT,
            saved_at TEXT,
            PRIMARY KEY (user_id, story_id)
        );
    """)


@app.get("/api/v1/portal/bookmarks", tags=["Portal Auth & Self-Service"])
def get_portal_bookmarks(request: Request):
    """Returns synced bookmarks for the signed-in subscriber (shared with Telegram)."""
    sess = _get_portal_session(request)
    if not sess:
        raise HTTPException(status_code=401, detail="Portal session required.")
    sub = get_subscription_by_email_or_customer(email=sess["email"])
    uid = int(sub["user_id"]) if sub else derive_web_user_id(sess["email"])
    conn = get_db_connection()
    _ensure_bookmarks_table(conn)
    rows = conn.execute("""
        SELECT s.* FROM user_bookmarks b
        JOIN stories s ON s.id LIKE (b.story_id || '%')
        WHERE b.user_id = ?
        ORDER BY b.saved_at DESC LIMIT 30
    """, (uid,)).fetchall()
    conn.close()
    return {"count": len(rows), "bookmarks": [serialize_story_row(r) for r in rows]}


@app.post("/api/v1/portal/bookmarks/{story_id}", tags=["Portal Auth & Self-Service"])
def add_portal_bookmark(story_id: str, request: Request):
    _verify_csrf_origin(request)
    sess = _get_portal_session(request)
    if not sess:
        raise HTTPException(status_code=401, detail="Portal session required.")
    sub = get_subscription_by_email_or_customer(email=sess["email"])
    uid = int(sub["user_id"]) if sub else derive_web_user_id(sess["email"])
    conn = get_db_connection()
    _ensure_bookmarks_table(conn)
    conn.execute(
        "INSERT OR REPLACE INTO user_bookmarks (user_id, story_id, saved_at) VALUES (?, ?, ?)",
        (uid, story_id[:12], datetime.now(timezone.utc).isoformat())
    )
    conn.commit()
    conn.close()
    return {"status": "saved", "story_id": story_id}


@app.delete("/api/v1/portal/bookmarks/{story_id}", tags=["Portal Auth & Self-Service"])
def remove_portal_bookmark(story_id: str, request: Request):
    _verify_csrf_origin(request)
    sess = _get_portal_session(request)
    if not sess:
        raise HTTPException(status_code=401, detail="Portal session required.")
    sub = get_subscription_by_email_or_customer(email=sess["email"])
    uid = int(sub["user_id"]) if sub else derive_web_user_id(sess["email"])
    conn = get_db_connection()
    _ensure_bookmarks_table(conn)
    conn.execute("DELETE FROM user_bookmarks WHERE user_id = ? AND story_id = ?", (uid, story_id[:12]))
    conn.commit()
    conn.close()
    return {"status": "removed", "story_id": story_id}


def _ensure_watchlist_table(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS user_watchlist (
            user_id INTEGER,
            keyword TEXT,
            added_at TEXT,
            PRIMARY KEY (user_id, keyword)
        );
    """)


@app.get("/api/v1/portal/watchlist", tags=["Portal Auth & Self-Service"])
def get_portal_watchlist(request: Request):
    """Returns tracked companies/keywords for the signed-in subscriber."""
    sess = _get_portal_session(request)
    if not sess:
        raise HTTPException(status_code=401, detail="Portal session required.")
    sub = get_subscription_by_email_or_customer(email=sess["email"])
    uid = int(sub["user_id"]) if sub else derive_web_user_id(sess["email"])
    conn = get_db_connection()
    _ensure_watchlist_table(conn)
    rows = conn.execute("SELECT keyword, added_at FROM user_watchlist WHERE user_id = ? ORDER BY added_at DESC", (uid,)).fetchall()
    conn.close()
    return {"count": len(rows), "keywords": [{"keyword": r[0], "added_at": r[1]} for r in rows]}


@app.post("/api/v1/portal/watchlist", tags=["Portal Auth & Self-Service"])
def add_portal_watchlist(request: Request, payload: Dict[str, Any]):
    """Adds a company or technology keyword to the subscriber's custom watchlist."""
    _verify_csrf_origin(request)
    sess = _get_portal_session(request)
    if not sess:
        raise HTTPException(status_code=401, detail="Portal session required.")
    kw = str(payload.get("keyword", "")).strip()
    if not kw or len(kw) > 48:
        raise HTTPException(status_code=400, detail="Keyword must be 1-48 characters.")
    sub = get_subscription_by_email_or_customer(email=sess["email"])
    uid = int(sub["user_id"]) if sub else derive_web_user_id(sess["email"])
    conn = get_db_connection()
    _ensure_watchlist_table(conn)
    conn.execute(
        "INSERT OR REPLACE INTO user_watchlist (user_id, keyword, added_at) VALUES (?, ?, ?)",
        (uid, kw, datetime.now(timezone.utc).isoformat()),
    )
    conn.commit()
    conn.close()
    return {"status": "added", "keyword": kw}


@app.delete("/api/v1/portal/watchlist/{keyword}", tags=["Portal Auth & Self-Service"])
def remove_portal_watchlist(keyword: str, request: Request):
    _verify_csrf_origin(request)
    sess = _get_portal_session(request)
    if not sess:
        raise HTTPException(status_code=401, detail="Portal session required.")
    sub = get_subscription_by_email_or_customer(email=sess["email"])
    uid = int(sub["user_id"]) if sub else derive_web_user_id(sess["email"])
    conn = get_db_connection()
    _ensure_watchlist_table(conn)
    conn.execute("DELETE FROM user_watchlist WHERE user_id = ? AND LOWER(keyword) = LOWER(?)", (uid, keyword.strip()))
    conn.commit()
    conn.close()
    return {"status": "removed", "keyword": keyword}


# ============================================================
#  6.8 ADMIN TELEMETRY & OBSERVABILITY
# ============================================================
@app.get("/api/v1/telemetry", tags=["Admin & Operations"])
def get_system_telemetry(auth: Dict[str, Any] = Depends(authenticate_api_key)):
    """(Admin Only) Unified telemetry from autonomous engine, syndication, and subscriptions."""
    if not is_admin_configured() or auth.get("tier") != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin privileges required.")

    health_file = os.path.join(DATA_DIR, "health_status.json")
    manifest_file = os.path.join(DATA_DIR, "exports", "syndication_manifest.json")

    health_data: Dict[str, Any] = {}
    if os.path.exists(health_file):
        try:
            with open(health_file, "r", encoding="utf-8") as f:
                health_data = json.load(f)
        except Exception:
            pass

    syndication_data: Dict[str, Any] = {}
    if os.path.exists(manifest_file):
        try:
            with open(manifest_file, "r", encoding="utf-8") as f:
                syndication_data = json.load(f)
        except Exception:
            pass

    conn = get_db_connection()
    total_users = conn.execute("SELECT COUNT(*) FROM user_subscriptions").fetchone()[0]
    pro_active = conn.execute(
        "SELECT COUNT(*) FROM user_subscriptions WHERE tier IN ('pro', 'vip', 'enterprise') AND status = 'active'"
    ).fetchone()[0]
    conn.close()

    investor = get_investor_metrics()
    pending_approvals = len(list_pending_approvals())

    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "autonomous_health": health_data,
        "syndication_manifest": syndication_data,
        "subscriptions": {
            "total_users": total_users,
            "pro_active": pro_active,
            "free_users": max(0, total_users - pro_active)
        },
        "investor_metrics": investor,
        "pending_approvals": pending_approvals
    }


# ============================================================
#  6.9 B2B AGENCY WORKSPACES & APPROVAL QUEUE
# ============================================================
@app.get("/api/v1/agency/workspaces", tags=["Agency & White-Label"])
def get_agency_workspaces(auth: Dict[str, Any] = Depends(authenticate_api_key)):
    if not _is_agency_routes_enabled():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agency endpoints are disabled.")
    if auth.get("tier") not in ("enterprise", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Enterprise or Admin privileges required.")
    return {
        "workspaces": list_workspaces(
            owner=str(auth.get("owner", "")),
            is_admin=(auth.get("tier") == "admin"),
        )
    }


@app.post("/api/v1/agency/workspaces", tags=["Agency & White-Label"])
def upsert_agency_workspace(payload: Dict[str, Any], auth: Dict[str, Any] = Depends(authenticate_api_key)):
    if not _is_agency_routes_enabled():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agency endpoints are disabled.")
    if auth.get("tier") not in ("enterprise", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Enterprise or Admin privileges required.")
    ws_id = str(payload.get("workspace_id", "")).strip()
    brand_name = str(payload.get("brand_name", "")).strip()
    if not ws_id or not brand_name:
        raise HTTPException(status_code=400, detail="workspace_id and brand_name are required.")
    from webhook_engine import validate_webhook_url
    slack_url = str(payload.get("slack_webhook_url", "")).strip()
    if slack_url:
        try:
            slack_url = validate_webhook_url(slack_url)
        except ValueError as ve:
            raise HTTPException(status_code=400, detail=f"Invalid slack_webhook_url: {ve}")
    clean_feeds: List[str] = []
    for feed_url in (payload.get("custom_feeds") or []):
        f_str = str(feed_url or "").strip()
        if not f_str:
            continue
        try:
            clean_feeds.append(validate_webhook_url(f_str))
        except ValueError as ve:
            raise HTTPException(status_code=400, detail=f"Invalid custom_feeds URL: {ve}")
    try:
        return create_or_update_workspace(
            workspace_id=ws_id,
            brand_name=brand_name,
            brand_tagline=str(payload.get("brand_tagline", "Institutional Tech Intelligence")),
            footer_text=str(payload.get("footer_text", "")),
            accent_color=str(payload.get("accent_color", "#38bdf8")),
            custom_feeds=clean_feeds,
            slack_webhook_url=slack_url,
            require_approval=bool(payload.get("require_approval", True)),
            owner=str(auth.get("owner", "")),
            is_admin=(auth.get("tier") == "admin"),
        )
    except PermissionError as pe:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(pe))


@app.get("/api/v1/agency/approvals", tags=["Agency & White-Label"])
def get_agency_approvals(
    workspace_id: Optional[str] = Query(None),
    item_status: str = Query("PENDING", alias="status"),
    auth: Dict[str, Any] = Depends(authenticate_api_key)
):
    if not _is_agency_routes_enabled():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agency endpoints are disabled.")
    if auth.get("tier") not in ("enterprise", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Enterprise or Admin privileges required.")
    return {
        "items": list_pending_approvals(
            workspace_id=workspace_id,
            status=item_status.upper(),
            owner=str(auth.get("owner", "")),
            is_admin=(auth.get("tier") == "admin"),
        )
    }


@app.post("/api/v1/agency/approvals/{item_id}/review", tags=["Agency & White-Label"])
def review_agency_approval(
    item_id: int,
    payload: Dict[str, str],
    auth: Dict[str, Any] = Depends(authenticate_api_key)
):
    if not _is_agency_routes_enabled():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agency endpoints are disabled.")
    if auth.get("tier") not in ("enterprise", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Enterprise or Admin privileges required.")
    decision = str(payload.get("decision", "")).strip().upper()
    try:
        updated = review_approval_item(
            item_id,
            decision,
            reviewer=str(auth.get("owner", "admin")),
            owner=str(auth.get("owner", "")),
            is_admin=(auth.get("tier") == "admin"),
        )
    except PermissionError as pe:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(pe))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not updated:
        raise HTTPException(status_code=404, detail="Approval item not found.")
    return updated


# ============================================================
#  7. INTERACTIVE WEB DASHBOARD
# ============================================================
_SECTOR_KEYWORDS = {
    "ai": ["ai", "llm", "model", "openai", "anthropic", "deepmind", "neural"],
    "security": ["security", "cve", "cyber", "hack", "zero-day", "malware", "breach"],
    "business": ["startup", "raises", "funding", "series", "venture", "valuation", "business"],
    "cloud": ["dev", "cloud", "github", "kubernetes", "linux", "rust", "api", "infra"],
    "space": ["space", "quantum", "orbit", "nasa", "satellite", "physics", "deep"],
    "hardware": ["chip", "nvidia", "semiconductor", "gpu", "hardware", "ev", "battery", "clean", "tesla"],
}


def _attach_lead_badges(stories: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    try:
        sids = [str(s.get("id") or "") for s in stories if s.get("id")]
        if not sids:
            return stories
        conn_lt = get_db_connection()
        ph = ",".join("?" for _ in sids)
        lt_rows = conn_lt.execute(
            f"""
            SELECT early_story_id, mainstream_source, MAX(lead_time_hours)
            FROM story_lead_times
            WHERE early_story_id IN ({ph})
            GROUP BY early_story_id
            """,
            sids,
        ).fetchall()
        conn_lt.close()
        lt_map = {str(r[0]): f"SPOTTED +{float(r[2]):.1f}H BEFORE {str(r[1]).split(',')[0].strip().upper()}" for r in lt_rows}
        for s in stories:
            if str(s.get("id") or "") in lt_map:
                s["lead_badge"] = lt_map[str(s["id"])]
    except Exception:
        pass
    return stories


def _query_public_stories(sector: str = "all", limit: int = 12, offset: int = 0) -> List[Dict[str, Any]]:
    """Queries deduplicated, 48h-recency-boosted stories with O(log N) index pre-selection and 20s cache."""
    from vault import _dedupe_story_rows
    sec_key = (sector or "all").strip().lower()
    total_stories = get_vault_stats().get("total_stories", 0)
    feed_cache_key = (sec_key, limit, offset, VAULT_DB_PATH, total_stories)
    now_ts = time.time()
    cached_feed = _PUBLIC_FEED_CACHE.get(feed_cache_key)
    if cached_feed and (now_ts - cached_feed["ts"]) < 20.0:
        return cached_feed["data"]

    conn = get_db_connection()
    cursor = conn.cursor()

    kws = _SECTOR_KEYWORDS.get(sec_key)
    fetch_cap = max(60, (offset + limit) * 4)

    if kws:
        clause = " OR ".join(["LOWER(category) LIKE ? OR LOWER(title) LIKE ?" for _ in kws])
        params: List[Any] = [p for k in kws for p in (f"%{k}%", f"%{k}%")]
        params.append(fetch_cap)
        cursor.execute(f"""
            SELECT * FROM stories
            WHERE ({clause})
            ORDER BY (virality_score + CASE WHEN substr(harvested_at, 1, 10) >= date('now', '-2 days') THEN 15 ELSE 0 END) DESC,
                     harvested_at DESC
            LIMIT ?
        """, params)
    else:
        cursor.execute("""
            SELECT * FROM (
                SELECT * FROM (SELECT * FROM stories ORDER BY harvested_at DESC LIMIT 600)
                UNION
                SELECT * FROM (SELECT * FROM stories ORDER BY virality_score DESC LIMIT 200)
            )
            ORDER BY (virality_score + CASE WHEN substr(harvested_at, 1, 10) >= date('now', '-2 days') THEN 15 ELSE 0 END) DESC,
                     harvested_at DESC
            LIMIT ?
        """, (fetch_cap,))

    raw_rows = [dict(x) for x in cursor.fetchall()]
    conn.close()
    deduped = _dedupe_story_rows(raw_rows)
    stories_out = [serialize_story_row(r) for r in deduped[offset:offset + limit]]
    from ripple_engine import attach_lightweight_ripples
    res = _attach_lead_badges(attach_lightweight_ripples(stories_out))
    if len(_PUBLIC_FEED_CACHE) >= 64:
        oldest = next(iter(_PUBLIC_FEED_CACHE), None)
        if oldest is not None:
            _PUBLIC_FEED_CACHE.pop(oldest, None)
    _PUBLIC_FEED_CACHE[feed_cache_key] = {"ts": now_ts, "data": res}
    return res


@app.get("/api/v1/public/intel", tags=["Institutional Intelligence"])
def get_public_intel_api():
    """Public intelligence endpoint powering the /intel analytics dashboards."""
    from ripple_engine import get_intel_dashboard_data, get_daily_diff_summary
    data = get_intel_dashboard_data()
    data["daily_diff"] = get_daily_diff_summary()
    return data


@app.get("/api/v1/intel/lead-time", tags=["Institutional Intelligence"])
def api_intel_lead_time(days: int = Query(30, ge=1, le=90)):
    """Returns ExtrovertNerd vs. Mainstream Media lead-time analytics and unpicked early alpha."""
    from alpha_tracker import get_lead_time_analytics
    return get_lead_time_analytics(days=days)


@app.get("/intel", response_class=HTMLResponse, tags=["Web Dashboard"])
def web_intel_hub(request: Request):
    """Renders the live Intelligence Hub (Funding, CVE Threat Board, Sector Heat Map, Under-Reported Gems; Lead-Time lazy-loaded)."""
    stats = get_vault_stats()
    total_stories = stats.get("total_stories", 0)
    cache_key = _page_cache_key(request, "/intel")
    cached_html = _get_cached_html(cache_key, total_stories)
    if cached_html is not None:
        return HTMLResponse(content=cached_html)

    from ripple_engine import get_intel_dashboard_data, get_daily_diff_summary
    intel = get_intel_dashboard_data()
    daily_diff = get_daily_diff_summary()
    resp = templates.TemplateResponse(
        request=request,
        name="intel.html",
        context={
            "total_stories": total_stories,
            "intel": intel,
            "daily_diff": daily_diff,
            "lead_time": None,
        },
    )
    _set_cached_html(cache_key, total_stories, resp.body.decode("utf-8"))
    return resp


@app.get("/entity/{entity_name}", response_class=HTMLResponse, tags=["Web Dashboard"])
def web_entity_page(entity_name: str, request: Request):
    """Renders the dedicated Company / Entity Intelligence Timeline page."""
    stats = get_vault_stats()
    total_stories = stats.get("total_stories", 0)
    cache_key = _page_cache_key(request, f"/entity/{entity_name.strip().lower()}")
    cached_html = _get_cached_html(cache_key, total_stories)
    if cached_html is not None:
        return HTMLResponse(content=cached_html)

    from ripple_engine import get_entity_dossier
    dossier = get_entity_dossier(entity_name)
    dossier["stories"] = [serialize_story_row(s) for s in dossier["stories"]]
    canonical_entity = urllib.parse.quote(str(dossier.get("entity") or entity_name).strip(), safe="")
    ledger_slug = _match_ledger_entity_slug(dossier.get("entity"))
    resp = templates.TemplateResponse(
        request=request,
        name="entity.html",
        context={
            "total_stories": total_stories,
            "dossier": dossier,
            "ledger_slug": ledger_slug,
            "canonical_path": f"/entity/{canonical_entity}",
        },
    )
    _set_cached_html(cache_key, total_stories, resp.body.decode("utf-8"))
    return resp


@app.get("/api/v1/public/feed", tags=["Stories & Radar"])
def get_public_feed(
    sector: str = Query("all", description="Sector filter: all, ai, security, business, cloud, space, hardware"),
    limit: int = Query(12, ge=1, le=30),
    offset: int = Query(0, ge=0),
):
    """Public unauthenticated feed endpoint for website sector tabs and pagination."""
    stories = _query_public_stories(sector=sector, limit=limit, offset=offset)
    return {"count": len(stories), "sector": sector, "offset": offset, "stories": stories}


@app.get("/rss.xml", tags=["Stories & Radar"])
def public_rss_feed(sector: str = Query("all"), limit: int = Query(25, ge=1, le=50)):
    """Public RSS 2.0 feed of curated ExtrovertNerd intelligence signals."""
    base_url = get_public_portal_url()
    stories = _query_public_stories(sector=sector, limit=limit, offset=0)
    items_xml = []
    for s in stories:
        title = html_lib.escape(str(s.get("title") or ""))
        sid = str(s.get("id") or "")
        ext_link = _sanitize_http_url(s.get("link"), "")
        link = html_lib.escape(f"{base_url}/story/{sid}" if sid else (ext_link or base_url))
        raw_desc = str(s.get("why_it_matters") or s.get("summary") or "")[:420]
        src_note = f" Source: {s.get('source') or 'Wire'}" + (f" ({ext_link})" if ext_link else "")
        desc = html_lib.escape((raw_desc + src_note)[:500])
        cat = html_lib.escape(str(s.get("category") or "Tech"))
        items_xml.append(
            f"<item><title>{title}</title><link>{link}</link>"
            f"<guid isPermaLink=\"true\">{link}</guid>"
            f"<category>{cat}</category><description>{desc}</description></item>"
        )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<rss version="2.0"><channel>'
        '<title>ExtrovertNerd Tech Intelligence</title>'
        f'<link>{html_lib.escape(base_url)}</link>'
        '<description>Curated multi-source AI, Security, Startups, and DeepTech intelligence.</description>'
        + "".join(items_xml)
        + "</channel></rss>"
    )
    return Response(content=xml, media_type="application/rss+xml; charset=utf-8")


@app.get("/feed.json", tags=["Stories & Radar"])
def public_json_feed(sector: str = Query("all"), limit: int = Query(25, ge=1, le=50)):
    """Public JSON Feed 1.1 of curated ExtrovertNerd intelligence signals."""
    base_url = get_public_portal_url()
    stories = _query_public_stories(sector=sector, limit=limit, offset=0)
    return {
        "version": "https://jsonfeed.org/version/1.1",
        "title": "ExtrovertNerd Tech Intelligence",
        "home_page_url": base_url,
        "feed_url": f"{base_url}/feed.json",
        "items": [
            {
                "id": s.get("id"),
                "url": f"{base_url}/story/{s.get('id')}",
                **({"external_url": _sanitize_http_url(s.get("link"), "")} if _sanitize_http_url(s.get("link"), "") else {}),
                "title": s.get("title"),
                "summary": s.get("why_it_matters") or s.get("summary"),
                "date_published": s.get("harvested_at"),
                "tags": [s.get("category")] if s.get("category") else [],
            }
            for s in stories
        ],
    }


@app.get("/indexnow-key.txt", include_in_schema=False)
def seo_indexnow_key_txt():
    """Serves configured IndexNow verification key for search-engine ping ownership."""
    key = (os.getenv("INDEXNOW_KEY") or "").strip()
    if not key or not re.fullmatch(r"[a-zA-Z0-9-]{8,128}", key):
        raise HTTPException(status_code=404, detail="IndexNow key is not configured.")
    return Response(content=key, media_type="text/plain; charset=utf-8")


@app.post("/api/v1/admin/indexnow/submit", tags=["Admin"])
def admin_submit_indexnow(payload: Dict[str, Any], auth: Dict[str, Any] = Depends(authenticate_api_key)):
    """(Admin Only) Submits updated canonical URLs to IndexNow."""
    if not is_admin_configured() or auth.get("tier") != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required.")
    urls = payload.get("urls") if isinstance(payload, dict) else []
    if not isinstance(urls, list):
        raise HTTPException(status_code=400, detail="urls must be a JSON array.")
    return submit_indexnow_urls([str(u) for u in urls])


@app.get("/robots.txt", include_in_schema=False)
def seo_robots_txt():
    """Crawler directives pointing search engines to the canonical XML sitemap."""
    portal_url = get_public_portal_url()
    body = "\n".join([
        "User-agent: *",
        "Allow: /",
        "Disallow: /portal",
        "Disallow: /api/",
        "",
        f"Sitemap: {portal_url}/sitemap.xml",
        "",
    ])
    return Response(content=body, media_type="text/plain; charset=utf-8")


@app.get("/sitemap.xml", include_in_schema=False)
def seo_sitemap_xml():
    """Dynamic XML sitemap covering public hubs, stories, entities, and Tech Promise Ledger routes (300s cache)."""
    base_url = get_public_portal_url()
    total_stories = get_vault_stats().get("total_stories", 0)
    ledger_db = _resolve_ledger_db_path()
    ledger_mtime = 0
    if ledger_db and os.path.exists(ledger_db):
        ledger_mtime = int(os.path.getmtime(ledger_db))
        wal_path = f"{ledger_db}-wal"
        if os.path.exists(wal_path):
            ledger_mtime = max(ledger_mtime, int(os.path.getmtime(wal_path)))
    sm_key = f"{base_url}:{VAULT_DB_PATH}:{total_stories}:{ledger_mtime}"
    now_ts = time.time()
    if _SITEMAP_CACHE["xml"] and _SITEMAP_CACHE["key"] == sm_key and (now_ts - _SITEMAP_CACHE["ts"]) < 300.0:
        return Response(content=_SITEMAP_CACHE["xml"], media_type="application/xml; charset=utf-8")
    static_entries = [
        ("/", "hourly", "1.0"),
        ("/intel", "hourly", "0.9"),
        ("/arcs", "daily", "0.8"),
        ("/radar", "hourly", "0.8"),
        ("/ledger", "hourly", "0.9"),
        ("/ledger/insights", "daily", "0.8"),
        ("/ledger/compare", "weekly", "0.7"),
        ("/ledger/methodology", "monthly", "0.6"),
        ("/pricing", "weekly", "0.7"),
        ("/docs", "weekly", "0.5"),
    ]

    url_blocks = []
    seen_locs = set()

    def _add_url(path: str, changefreq: str, priority: str, lastmod: str = "") -> None:
        loc = f"{base_url}{path}"
        if loc in seen_locs:
            return
        seen_locs.add(loc)
        lm_tag = ""
        if lastmod:
            lm_clean = str(lastmod).strip()[:10]
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", lm_clean):
                lm_tag = f"<lastmod>{html_lib.escape(lm_clean)}</lastmod>"
        url_blocks.append(
            f"<url><loc>{html_lib.escape(loc)}</loc>{lm_tag}"
            f"<changefreq>{html_lib.escape(changefreq)}</changefreq>"
            f"<priority>{html_lib.escape(priority)}</priority></url>"
        )

    for path, freq, prio in static_entries:
        _add_url(path, freq, prio)

    conn = None
    try:
        conn = get_db_connection()
        story_rows = conn.execute(
            "SELECT id, title, summary, why_it_matters, metrics, virality_score, harvested_at FROM stories ORDER BY harvested_at DESC LIMIT 5000"
        ).fetchall()
        seen_cves = set()
        for r in story_rows:
            rd = dict(r)
            rd["metrics"] = safe_json_loads(rd.get("metrics"), [])
            sid = str(rd.get("id") or "").strip()
            if sid and not _is_thin_story(rd):
                _add_url(
                    f"/story/{urllib.parse.quote(sid, safe='')}",
                    "weekly",
                    "0.7",
                    str(rd.get("harvested_at") or ""),
                )
            cve_blob = f"{rd.get('title') or ''} {rd.get('summary') or ''} {' '.join(str(m) for m in rd['metrics'])}"
            for cve in _extract_cve_ids(cve_blob):
                if cve not in seen_cves:
                    seen_cves.add(cve)
                    _add_url(f"/cve/{cve}", "weekly", "0.8", str(rd.get("harvested_at") or ""))

        arc_rows = conn.execute(
            "SELECT arc_id, last_updated FROM story_arcs ORDER BY last_updated DESC LIMIT 1000"
        ).fetchall()
        for r in arc_rows:
            aid = str(r["arc_id"] or "").strip()
            if aid:
                _add_url(
                    f"/arc/{urllib.parse.quote(aid, safe='')}",
                    "daily",
                    "0.8",
                    str(r["last_updated"] or ""),
                )

        entity_rows = conn.execute(
            """
            SELECT primary_entity, MAX(harvested_at) AS latest_at
            FROM stories
            WHERE primary_entity IS NOT NULL
              AND TRIM(primary_entity) != ''
              AND LOWER(TRIM(primary_entity)) != 'technology ecosystem'
            GROUP BY TRIM(primary_entity)
            ORDER BY COUNT(*) DESC, latest_at DESC
            LIMIT 2000
            """
        ).fetchall()
        for r in entity_rows:
            ename = str(r["primary_entity"] or "").strip()
            if ename:
                _add_url(
                    f"/entity/{urllib.parse.quote(ename, safe='')}",
                    "daily",
                    "0.7",
                    str(r["latest_at"] or ""),
                )
    except Exception:
        pass
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    ledger_db = _resolve_ledger_db_path()
    if ledger_db:
        lconn = None
        try:
            lconn = sqlite3.connect(f"file:{ledger_db}?mode=ro", uri=True, timeout=5.0)
            lconn.execute("PRAGMA busy_timeout=5000;")
            lconn.row_factory = sqlite3.Row
            l_entities = lconn.execute(
                """
                SELECT e.slug, e.country, e.entity_type, COUNT(c.id) AS claim_count
                FROM entities e
                LEFT JOIN entity_claims c ON c.entity_id = e.id AND c.review_status = 'approved'
                  AND NOT EXISTS (SELECT 1 FROM entity_claims s WHERE s.supersedes_id = c.id)
                WHERE e.tracked = 1
                GROUP BY e.id
                ORDER BY claim_count DESC, e.slug ASC
                """
            ).fetchall()
            country_slug_map = {
                "US": "usa", "CN": "china", "IN": "india", "EU": "eu", "UK": "uk",
                "TW": "taiwan", "KR": "south-korea", "JP": "japan", "CA": "canada", "GLOBAL": "global",
            }
            sector_slug_map = {
                "lab": "ai-labs", "chip": "chips", "cloud": "cloud", "saas": "saas", "oss_project": "open-source",
            }
            top_compare_slugs: List[str] = []
            for r in l_entities:
                slug = str(r["slug"] or "").strip()
                if slug:
                    _add_url(
                        f"/ledger/entity/{urllib.parse.quote(slug, safe='')}",
                        "daily",
                        "0.8",
                    )
                    if len(top_compare_slugs) < 6:
                        top_compare_slugs.append(slug)
                c_slug = country_slug_map.get(str(r["country"] or "").upper())
                if c_slug:
                    _add_url(f"/ledger/country/{c_slug}", "daily", "0.7")
                s_slug = sector_slug_map.get(str(r["entity_type"] or "").lower())
                if s_slug:
                    _add_url(f"/ledger/sector/{s_slug}", "daily", "0.7")

            for i in range(len(top_compare_slugs)):
                for j in range(i + 1, len(top_compare_slugs)):
                    _add_url(
                        f"/ledger/compare/{top_compare_slugs[i]}-vs-{top_compare_slugs[j]}",
                        "weekly",
                        "0.7",
                    )

            l_claims = lconn.execute(
                """
                SELECT c.id, COALESCE(c.claim_date, c.created_at) AS lastmod
                FROM entity_claims c
                JOIN entities e ON e.id = c.entity_id
                WHERE c.review_status = 'approved' AND e.tracked = 1
                  AND NOT EXISTS (SELECT 1 FROM entity_claims s WHERE s.supersedes_id = c.id)
                ORDER BY c.id DESC
                LIMIT 5000
                """
            ).fetchall()
            for r in l_claims:
                cid = r["id"]
                if cid is not None:
                    _add_url(
                        f"/ledger/claim/{int(cid)}",
                        "weekly",
                        "0.7",
                        str(r["lastmod"] or ""),
                    )
        except Exception:
            pass
        finally:
            if lconn is not None:
                try:
                    lconn.close()
                except Exception:
                    pass

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(url_blocks)
        + "\n</urlset>\n"
    )
    _SITEMAP_CACHE.update({"ts": time.time(), "key": sm_key, "xml": xml})
    return Response(content=xml, media_type="application/xml; charset=utf-8")


@app.head("/", include_in_schema=False)
def root_head():
    """Zero-body HEAD response for Render/load-balancer root health probes."""
    return Response(status_code=200)


@app.get("/", response_class=HTMLResponse, tags=["Web Dashboard"])
def web_dashboard(request: Request):
    """Renders the ExtrovertNerd Tech Intelligence Subscriber Portal."""
    stats = get_vault_stats()
    total_stories = stats.get("total_stories", 0)
    cache_key = _page_cache_key(request, "/")
    cached_html = _get_cached_html(cache_key, total_stories)
    if cached_html is not None:
        return HTMLResponse(content=cached_html)

    raw_trends = compute_trend_velocity()[:6]
    emoji_re = re.compile(r'[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]')
    trends = []
    for t in raw_trends:
        t_clean = dict(t)
        t_clean["status"] = emoji_re.sub("", str(t_clean.get("status", ""))).strip() or "[SURGE]"
        trends.append(t_clean)
    arcs = list_recent_arcs(limit=3)
    top_stories = _query_public_stories(sector="all", limit=12, offset=0)
    from ripple_engine import get_daily_diff_summary
    daily_diff = get_daily_diff_summary()

    latest_audio_url = None
    try:
        audio_dir = os.path.join(BASE_DIR, "static", "audio")
        if os.path.isdir(audio_dir):
            mp3s = sorted(
                (f for f in os.listdir(audio_dir) if f.startswith("daily_pulse_") and f.endswith(".mp3")),
                reverse=True,
            )
            if mp3s:
                latest_audio_url = f"/static/audio/{mp3s[0]}"
    except Exception:
        latest_audio_url = None

    resp = templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "total_stories": total_stories,
            "trends": trends,
            "arcs": arcs,
            "stories": top_stories,
            "daily_diff": daily_diff,
            "latest_audio_url": latest_audio_url,
        }
    )
    _set_cached_html(cache_key, total_stories, resp.body.decode("utf-8"))
    return resp


@app.get("/arcs", response_class=HTMLResponse, tags=["Web Dashboard"])
def web_arcs_page(request: Request):
    """Dedicated Story Arcs chronological saga explorer page."""
    stats = get_vault_stats()
    total_stories = stats.get("total_stories", 0)
    cache_key = _page_cache_key(request, "/arcs")
    cached_html = _get_cached_html(cache_key, total_stories)
    if cached_html is not None:
        return HTMLResponse(content=cached_html)

    arcs = list_recent_arcs(limit=24)
    resp = templates.TemplateResponse(
        request=request,
        name="arcs.html",
        context={
            "total_stories": total_stories,
            "arcs": arcs
        }
    )
    _set_cached_html(cache_key, total_stories, resp.body.decode("utf-8"))
    return resp


@app.get("/radar", response_class=HTMLResponse, tags=["Web Dashboard"])
def web_radar_page(request: Request):
    """Dedicated Pre-Viral Velocity, Venture, Security, and Telegram Channel directory page."""
    from platforms.telegram_pro.config import NICHE_CATALOG
    stats = get_vault_stats()
    total_stories = stats.get("total_stories", 0)
    cache_key = _page_cache_key(request, "/radar")
    cached_html = _get_cached_html(cache_key, total_stories)
    if cached_html is not None:
        return HTMLResponse(content=cached_html)

    emoji_re = re.compile(r'[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]')
    trends = []
    for t in compute_trend_velocity()[:10]:
        t_clean = dict(t)
        t_clean["status"] = emoji_re.sub("", str(t_clean.get("status", ""))).strip() or "[SURGE]"
        trends.append(t_clean)

    conn = get_db_connection()
    funding_rows = conn.execute(
        "SELECT * FROM stories WHERE LOWER(category) LIKE '%venture%' OR LOWER(category) LIKE '%startup%' OR LOWER(category) LIKE '%business%' ORDER BY virality_score DESC, harvested_at DESC LIMIT 8"
    ).fetchall()
    security_rows = conn.execute(
        "SELECT * FROM stories WHERE LOWER(category) LIKE '%security%' OR LOWER(category) LIKE '%cyber%' ORDER BY virality_score DESC, harvested_at DESC LIMIT 8"
    ).fetchall()
    conn.close()

    from source_manager import get_source_telemetry
    source_telemetry = get_source_telemetry(limit=12)

    public_channels = {
        k: {
            "title": ch.get("title", ""),
            "description": ch.get("description", ""),
            "price_usd": ch.get("price_usd", 0),
            "stars": ch.get("stars", 0),
        }
        for k, ch in NICHE_CATALOG.items()
    }

    resp = templates.TemplateResponse(
        request=request,
        name="radar.html",
        context={
            "total_stories": total_stories,
            "trends": trends,
            "funding_stories": [serialize_story_row(r) for r in funding_rows],
            "security_stories": [serialize_story_row(r) for r in security_rows],
            "channels": public_channels,
            "source_telemetry": source_telemetry,
        }
    )
    _set_cached_html(cache_key, total_stories, resp.body.decode("utf-8"))
    return resp


@app.get("/api/v1/sources/telemetry", tags=["Stories & Radar"])
def api_source_telemetry(limit: int = Query(18, ge=1, le=50), auth: Dict[str, Any] = Depends(authenticate_api_key)):
    """Returns adaptive source scores, learned UTC publish windows, and discovered candidate domains."""
    from source_manager import get_source_telemetry
    return get_source_telemetry(limit=limit)


@app.get("/pricing", response_class=HTMLResponse, tags=["Web Dashboard"])
def web_pricing_page(request: Request):
    """Dedicated Free vs. Pro membership and Stripe/Telegram Stars checkout page."""
    stats = get_vault_stats()
    return templates.TemplateResponse(
        request=request,
        name="pricing.html",
        context={"total_stories": stats.get("total_stories", 0)}
    )


@app.get("/portal", response_class=HTMLResponse, tags=["Web Dashboard"])
def web_portal_page(request: Request):
    """Dedicated Subscriber Portal for magic-link login, bookmarks, Signal Pager, and API keys."""
    stats = get_vault_stats()
    return templates.TemplateResponse(
        request=request,
        name="portal.html",
        context={"total_stories": stats.get("total_stories", 0)}
    )


@app.get("/story/{story_id}", response_class=HTMLResponse, tags=["Web Dashboard"])
def public_story_permalink(story_id: str, request: Request):
    """SEO-friendly shareable story permalink with OpenGraph metadata and related follow-up coverage."""
    stats = get_vault_stats()
    total_stories = stats.get("total_stories", 0)
    cache_key = _page_cache_key(request, f"/story/{story_id}")
    cached_html = _get_cached_html(cache_key, total_stories, ttl=60.0)
    if cached_html is not None:
        return HTMLResponse(content=cached_html)

    conn = get_db_connection()
    row = conn.execute("SELECT * FROM stories WHERE id = ? LIMIT 1", (story_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Story not found.")
    s = serialize_story_row(row)

    entity = str(s.get("primary_entity") or "").strip()
    cat = str(s.get("category") or "").strip()
    rel_rows = []
    if entity and entity.lower() != "technology ecosystem":
        rel_rows = conn.execute(
            "SELECT * FROM stories WHERE id != ? AND (primary_entity LIKE ? OR title LIKE ?) ORDER BY harvested_at DESC LIMIT 8",
            (story_id, f"%{entity}%", f"%{entity}%"),
        ).fetchall()
    if len(rel_rows) < 4 and cat:
        extra = conn.execute(
            "SELECT * FROM stories WHERE id != ? AND category = ? ORDER BY harvested_at DESC LIMIT 8",
            (story_id, cat),
        ).fetchall()
        rel_rows = list(rel_rows) + list(extra)
    conn.close()

    from vault import _dedupe_story_rows
    related = [serialize_story_row(r) for r in _dedupe_story_rows([dict(x) for x in rel_rows]) if r["id"] != story_id][:4]
    from ripple_engine import compute_story_ripples, get_early_signal_lead_time
    ripple_data = compute_story_ripples(s)
    early_signal = get_early_signal_lead_time(s)
    ledger_slug = _match_ledger_entity_slug(entity)
    cve_ids = _extract_cve_ids(
        f"{s.get('title') or ''} {s.get('summary') or ''} {' '.join(str(m) for m in (s.get('metrics') or []))}"
    )
    seo_noindex = bool(getattr(request.state, "seo_noindex", False)) or _is_thin_story(s)

    resp = templates.TemplateResponse(
        request=request,
        name="story.html",
        context={
            "total_stories": total_stories,
            "story": s,
            "related_stories": related,
            "ripple_data": ripple_data,
            "early_signal": early_signal,
            "ledger_slug": ledger_slug,
            "cve_ids": cve_ids,
            "seo_noindex": seo_noindex,
        }
    )
    _set_cached_html(cache_key, total_stories, resp.body.decode("utf-8"))
    return resp


@app.get("/arc/{arc_id}", response_class=HTMLResponse, tags=["Web Dashboard"])
def public_arc_page(arc_id: str, request: Request):
    """Dedicated crawlable chronological timeline page for a developing Story Arc."""
    stats = get_vault_stats()
    total_stories = stats.get("total_stories", 0)
    cache_key = _page_cache_key(request, f"/arc/{arc_id}")
    cached_html = _get_cached_html(cache_key, total_stories, ttl=60.0)
    if cached_html is not None:
        return HTMLResponse(content=cached_html)

    arc = get_story_arc(arc_id)
    if not arc:
        raise HTTPException(status_code=404, detail="Story arc not found.")
    arc_entity = str(arc.get("primary_entity") or "").strip()
    if arc_entity.lower() in ("technology ecosystem", "general", "unknown"):
        arc_entity = ""
    ledger_slug = _match_ledger_entity_slug(arc_entity) if arc_entity else None
    resp = templates.TemplateResponse(
        request=request,
        name="arc.html",
        context={
            "total_stories": total_stories,
            "arc": arc,
            "arc_entity": arc_entity,
            "ledger_slug": ledger_slug,
            "canonical_path": f"/arc/{urllib.parse.quote(arc_id, safe='')}",
        },
    )
    _set_cached_html(cache_key, total_stories, resp.body.decode("utf-8"))
    return resp


@app.get("/cve/{cve_id}", response_class=HTMLResponse, tags=["Web Dashboard"])
def public_cve_page(cve_id: str, request: Request):
    """Dedicated SEO landing page for tracked CVE security advisories and affected vendors."""
    raw = (cve_id or "").strip()
    if not re.fullmatch(r"CVE-\d{4}-\d{4,8}", raw, flags=re.I):
        raise HTTPException(status_code=404, detail="CVE advisory not found.")
    norm_cve = raw.upper()

    stats = get_vault_stats()
    total_stories = stats.get("total_stories", 0)
    cache_key = _page_cache_key(request, f"/cve/{norm_cve}")
    cached_html = _get_cached_html(cache_key, total_stories, ttl=60.0)
    if cached_html is not None:
        return HTMLResponse(content=cached_html)

    conn = get_db_connection()
    rows = conn.execute(
        """
        SELECT * FROM stories
        WHERE UPPER(title) LIKE ? OR UPPER(summary) LIKE ? OR UPPER(metrics) LIKE ?
        ORDER BY harvested_at DESC
        LIMIT 50
        """,
        (f"%{norm_cve}%", f"%{norm_cve}%", f"%{norm_cve}%"),
    ).fetchall()
    conn.close()
    if not rows:
        raise HTTPException(status_code=404, detail="CVE advisory not found.")

    stories = [serialize_story_row(r) for r in rows]
    seen_ents = set()
    affected_entities = []
    for s in stories:
        pe = str(s.get("primary_entity") or "").strip()
        if pe and pe.lower() not in ("technology ecosystem", "general", "unknown") and pe.lower() not in seen_ents:
            seen_ents.add(pe.lower())
            affected_entities.append({"name": pe, "ledger_slug": _match_ledger_entity_slug(pe)})

    latest_date = str((stories[0].get("harvested_at") or "") if stories else "")
    resp = templates.TemplateResponse(
        request=request,
        name="cve.html",
        context={
            "total_stories": total_stories,
            "cve_id": norm_cve,
            "stories": stories,
            "affected_entities": affected_entities,
            "latest_date": latest_date,
            "canonical_path": f"/cve/{norm_cve}",
        },
    )
    _set_cached_html(cache_key, total_stories, resp.body.decode("utf-8"))
    return resp


@app.get("/terms", response_class=HTMLResponse, tags=["Web Dashboard"])
def terms_of_service(request: Request):
    """Institutional Terms of Service & Source Attribution Policy."""
    stats = get_vault_stats()
    return templates.TemplateResponse(
        request=request,
        name="legal.html",
        context={
            "total_stories": stats.get("total_stories", 0),
            "page_title": "Terms of Service",
            "page_subtitle": "Source attribution, institutional usage, and Pro billing terms for ExtrovertNerd Tech Intelligence.",
            "sections": [
                {
                    "heading": "Intelligence & Attribution",
                    "body": "ExtrovertNerd provides autonomous technology intelligence, synthesis, and quantitative metric extraction. All original reporting remains the property of its respective publishers and is linked directly for attribution."
                },
                {
                    "heading": "Subscriptions & Billing",
                    "body": "Pro memberships ($29.00 USD/month via Stripe or 500 Telegram Stars) grant 30-day access to institutional capabilities and may be cancelled anytime via the Stripe Billing Portal."
                }
            ]
        }
    )


@app.get("/privacy", response_class=HTMLResponse, tags=["Web Dashboard"])
def privacy_policy(request: Request):
    """Privacy Policy for ExtrovertNerd Tech Intelligence."""
    stats = get_vault_stats()
    return templates.TemplateResponse(
        request=request,
        name="legal.html",
        context={
            "total_stories": stats.get("total_stories", 0),
            "page_title": "Privacy Policy",
            "page_subtitle": "Minimal data collection and payment isolation for ExtrovertNerd subscribers.",
            "sections": [
                {
                    "heading": "Data Collection",
                    "body": "We collect only the minimum subscriber data required to deliver briefings, process Stripe and Telegram Stars entitlements, store synced bookmarks, and enforce API rate limits."
                },
                {
                    "heading": "Payment Security",
                    "body": "Payment card details are handled exclusively by Stripe and Telegram. ExtrovertNerd never stores raw payment card numbers."
                }
            ]
        }
    )


@app.api_route("/ledger", methods=["GET", "POST", "HEAD", "OPTIONS"], include_in_schema=False)
@app.api_route("/ledger/{subpath:path}", methods=["GET", "POST", "HEAD", "OPTIONS"], include_in_schema=False)
async def mount_tech_promise_ledger(request: Request, subpath: str = ""):
    """Proxies isolated Tech Promise Ledger app seamlessly under /ledger."""
    from ledger_bridge import proxy_ledger_request
    return await proxy_ledger_request(request, subpath)


if __name__ == "__main__":
    import uvicorn
    print("Launching ExtrovertNerd Tech Intelligence API & Dashboard on http://localhost:8000...")
    uvicorn.run("api:app", host="0.0.0.0", port=8000, reload=True)
