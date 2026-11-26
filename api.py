import os
import re
import json
import sqlite3
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
import stripe
from fastapi import FastAPI, Query, HTTPException, Depends, Header, BackgroundTasks, Request, Response, status
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.templating import Jinja2Templates
from config import DATA_DIR
from vault import get_db_connection, get_vault_stats, list_recent_arcs, get_story_arc, get_categorized_digest
from velocity import compute_trend_velocity, get_pre_viral_alerts
from auth_manager import authenticate_api_key, generate_new_api_key, get_key_quota_info
from platforms.telegram_pro.pdf_dossier_generator import generate_story_pdf_dossier
from platforms.telegram_pro.subscription_engine import (
    activate_stripe_subscription,
    deactivate_stripe_subscription,
    get_user_subscription,
    get_subscription_by_email_or_customer
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

app = FastAPI(
    title="ExtrovertNerd Enterprise Tech Intelligence API",
    description=(
        "Industrial-grade autonomous intelligence API delivering multi-source deduplicated tech news, "
        "chronological story arcs, extracted metrics (funding, CVEs, parameter counts), executive direct quotes, "
        "and pre-viral trend velocity feeds. Powers internal bots, public portals, and B2B subscribers."
    ),
    version="2.5.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# Enable CORS for external web frontend integration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_rate_limit_headers(request: Request, call_next):
    """Automatically injects standard X-RateLimit headers for authenticated callers."""
    response: Response = await call_next(request)
    key = request.headers.get("x-api-key") or request.query_params.get("api_key")
    if key:
        quota = get_key_quota_info(key)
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


def serialize_story_row(r: Any) -> Dict[str, Any]:
    """Transforms a raw SQLite story row or dictionary into an enterprise-ready JSON document."""
    d = dict(r) if not isinstance(r, dict) else dict(r)
    d["metrics"] = safe_json_loads(d.get("metrics"), [])
    d["key_quotes"] = safe_json_loads(d.get("key_quotes"), [])
    d["key_people"] = safe_json_loads(d.get("key_people"), [])
    d["tech_tags"] = safe_json_loads(d.get("tech_tags"), [])
    d["executive_impact"] = safe_json_loads(d.get("executive_impact"), {})
    d["key_developments"] = safe_json_loads(d.get("key_developments"), [])
    d["arc_timeline"] = safe_json_loads(d.get("arc_timeline"), [])
    return d


# ============================================================
#  1. HEALTH, METRICS & KEY MANAGEMENT
# ============================================================
@app.get("/health", tags=["System & Health"], include_in_schema=False)
@app.get("/api/v1/health", tags=["System & Health"])
def api_health():
    """System heartbeat and database health check."""
    try:
        stats = get_vault_stats()
        return {
            "status": "healthy",
            "service": "ExtrovertNerd Intelligence API",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "database": {
                "status": "connected",
                "indexed_stories": stats.get("total_stories", 0),
                "categories": len(stats.get("categories", {}))
            }
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database connection error: {str(e)}")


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
    tier: str = Query("free", description="Subscription tier: free, pro, enterprise"),
    owner: str = Query(..., description="Subscriber email or organization name"),
    auth: Dict[str, Any] = Depends(authenticate_api_key)
):
    """(Admin Only) Generates a new cryptographically secure API key for subscribers."""
    if auth.get("tier") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required to generate commercial API keys."
        )
    return generate_new_api_key(tier=tier, owner=owner)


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


@app.get("/api/v1/stories/{story_id}/pdf", tags=["Stories & Radar"])
def download_story_pdf(story_id: str):
    """Generates and returns the 2-page institutional PDF memorandum for a story."""
    try:
        pdf_path = generate_story_pdf_dossier(story_id)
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


@app.get("/api/v1/search", tags=["Stories & Radar"])
def search_stories(
    q: str = Query(..., min_length=2, description="Search keyword or phrase"),
    limit: int = Query(25, ge=1, le=100),
    auth: Dict[str, Any] = Depends(authenticate_api_key)
):
    """Full-text search across titles, summaries, entities, and why-it-matters statements."""
    conn = get_db_connection()
    cursor = conn.cursor()

    term = f"%{q.strip()}%"
    cursor.execute("""
        SELECT * FROM stories
        WHERE title LIKE ? OR summary LIKE ? OR why_it_matters LIKE ? OR primary_entity LIKE ?
        ORDER BY virality_score DESC, harvested_at DESC LIMIT ?
    """, (term, term, term, term, limit))

    rows = [serialize_story_row(r) for r in cursor.fetchall()]
    conn.close()

    return {
        "query": q,
        "count": len(rows),
        "results": rows
    }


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
    if auth.get("tier") != "admin":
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
def newsletter_subscribe(payload: Dict[str, str]):
    """Collects reader email subscriptions for The Daily Byte newsletter."""
    email = payload.get("email", "").strip()
    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="Invalid email address.")
    from vault import save_subscriber
    success = save_subscriber(email)
    if success:
        return {"status": "subscribed", "email": email, "message": "Successfully subscribed to The Daily Byte."}
    else:
        raise HTTPException(status_code=500, detail="Subscription failed.")


# ============================================================
#  6.6 STRIPE SAAS BILLING & SUBSCRIPTION ACTIVATION ($29/MO)
# ============================================================
@app.post("/api/v1/billing/checkout", tags=["Billing & Subscriptions"])
def create_stripe_checkout(payload: Dict[str, Any], request: Request):
    """Creates a Stripe Checkout Session for ExtrovertNerd Pro ($29/mo)."""
    email = str(payload.get("email", "")).strip()
    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="Valid subscriber email is required.")

    telegram_user_id = payload.get("telegram_user_id")
    base_url = str(request.base_url).rstrip("/")
    success_url = str(payload.get("success_url") or f"{base_url}/?checkout=success")
    cancel_url = str(payload.get("cancel_url") or f"{base_url}/?checkout=cancelled")

    stripe_key = os.getenv("STRIPE_SECRET_KEY", "").strip()
    if not stripe_key:
        return {
            "status": "sandbox_offline",
            "has_credentials": False,
            "checkout_url": None,
            "message": "Stripe credentials not configured (STRIPE_SECRET_KEY). Sandbox mode active."
        }

    stripe.api_key = stripe_key
    price_id = os.getenv("STRIPE_PRICE_ID", "").strip()
    if price_id:
        line_items = [{"price": price_id, "quantity": 1}]
    else:
        line_items = [{
            "price_data": {
                "currency": "usd",
                "product_data": {
                    "name": "ExtrovertNerd Tech Intelligence Pro",
                    "description": "Unlimited interrogation, 1-tap PDF dossiers, bespoke signal pager, and VIP Master Wire."
                },
                "unit_amount": 2900,
                "recurring": {"interval": "month"}
            },
            "quantity": 1
        }]

    metadata = {"email": email, "tier": "pro"}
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


@app.post("/api/v1/billing/webhook", tags=["Billing & Subscriptions"])
async def stripe_webhook(request: Request):
    """Handles Stripe webhook events to activate or revoke Pro/VIP tier in user_subscriptions."""
    raw_body = await request.body()
    sig_header = request.headers.get("stripe-signature", "")
    webhook_secret = os.getenv("STRIPE_WEBHOOK_SECRET", "").strip()

    if webhook_secret:
        try:
            event = stripe.Webhook.construct_event(raw_body, sig_header, webhook_secret)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Invalid Stripe webhook signature: {str(e)}")
    else:
        try:
            event = json.loads(raw_body.decode("utf-8"))
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid JSON webhook payload.")

    event_type = event.get("type", "")
    obj = (event.get("data") or {}).get("object") or {}

    if event_type in ("checkout.session.completed", "invoice.paid", "customer.subscription.updated"):
        metadata = obj.get("metadata") or {}
        tg_raw = metadata.get("telegram_user_id") or obj.get("client_reference_id")
        tg_uid = None
        if tg_raw and str(tg_raw).isdigit():
            tg_uid = int(tg_raw)

        customer_details = obj.get("customer_details") or {}
        email = (
            metadata.get("email")
            or obj.get("customer_email")
            or customer_details.get("email")
            or ""
        )
        customer_id = str(obj.get("customer") or "")
        subscription_id = str(obj.get("subscription") or obj.get("id") or "")

        if email or tg_uid:
            sub = activate_stripe_subscription(
                user_id=tg_uid,
                email=email,
                stripe_customer_id=customer_id,
                stripe_subscription_id=subscription_id,
                duration_days=30
            )
            return {
                "status": "processed",
                "event_type": event_type,
                "tier": sub.get("tier"),
                "user_id": sub.get("user_id")
            }

    elif event_type == "customer.subscription.deleted":
        customer_id = str(obj.get("customer") or "")
        deactivated = deactivate_stripe_subscription(customer_id)
        return {
            "status": "processed",
            "event_type": event_type,
            "deactivated": deactivated
        }

    return {"status": "ignored", "event_type": event_type}


@app.get("/api/v1/billing/status", tags=["Billing & Subscriptions"])
def billing_status(
    telegram_user_id: Optional[int] = Query(None),
    email: Optional[str] = Query(None)
):
    """Returns active subscription tier for a Telegram user ID or subscriber email."""
    if telegram_user_id is not None:
        return get_user_subscription(telegram_user_id)
    if email:
        sub = get_subscription_by_email_or_customer(email=email)
        if sub:
            return sub
    raise HTTPException(status_code=400, detail="Provide telegram_user_id or email.")


# ============================================================
#  7. INTERACTIVE WEB DASHBOARD
# ============================================================
@app.get("/", response_class=HTMLResponse, tags=["Web Dashboard"])
def web_dashboard(request: Request):
    """Renders the ExtrovertNerd Tech Intelligence Subscriber Portal."""
    stats = get_vault_stats()
    raw_trends = compute_trend_velocity()[:6]
    emoji_re = re.compile(r'[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]')
    trends = []
    for t in raw_trends:
        t_clean = dict(t)
        t_clean["status"] = emoji_re.sub("", str(t_clean.get("status", ""))).strip() or "[SURGE]"
        trends.append(t_clean)
    arcs = list_recent_arcs(limit=3)

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM stories
        ORDER BY virality_score DESC, harvested_at DESC
        LIMIT 24
    """)
    top_stories = [serialize_story_row(r) for r in cursor.fetchall()]
    conn.close()

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "total_stories": stats.get("total_stories", 0),
            "trends": trends,
            "arcs": arcs,
            "stories": top_stories
        }
    )


if __name__ == "__main__":
    import uvicorn
    print("Launching ExtrovertNerd Tech Intelligence API & Dashboard on http://localhost:8000...")
    uvicorn.run("api:app", host="0.0.0.0", port=8000, reload=True)
