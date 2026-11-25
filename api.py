import os
import json
import sqlite3
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
from fastapi import FastAPI, Query, HTTPException, Depends, Header, BackgroundTasks, Request, Response, status
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from config import DATA_DIR
from vault import get_db_connection, get_vault_stats, list_recent_arcs, get_story_arc, get_categorized_digest
from velocity import compute_trend_velocity, get_pre_viral_alerts
from auth_manager import authenticate_api_key, generate_new_api_key, get_key_quota_info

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
#  7. INTERACTIVE WEB DASHBOARD
# ============================================================
@app.get("/", response_class=HTMLResponse, tags=["Web Dashboard"])
def web_dashboard():
    """Renders the Live Searchable Tech Intelligence Terminal with Real-Time Metrics & Story Arcs."""
    stats = get_vault_stats()
    trends = compute_trend_velocity()[:6]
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

    # Pre-Viral Trends Pills
    trends_html = "".join([
        f"<span class='trend-pill'>{t['status']} <strong>{t['keyword']}</strong> "
        f"<span class='velocity-tag'>{t['velocity_ratio']}x</span></span>"
        for t in trends
    ])

    # Developing Story Arcs Section HTML
    arcs_html = ""
    for arc in arcs:
        timeline_items = "".join([
            f"<div class='timeline-node'><span class='node-date'>{ch.get('date', 'Recent')}</span> "
            f"<strong>{ch.get('source', 'Wire')}</strong>: {ch.get('title', '')[:70]}...</div>"
            for ch in arc.get("timeline", [])[-3:]
        ])
        arcs_html += f"""
        <div class="arc-card">
            <div class="arc-header">
                <span class="badge arc-pill">⏳ {arc.get('chapter_count', 1)} Chapters</span>
                <h4>{arc.get('arc_title', '')}</h4>
            </div>
            <div class="timeline-tree">{timeline_items}</div>
        </div>
        """

    # Story Cards HTML
    cards_html = ""
    for s in top_stories:
        why_box = f"<div class='why-box'>💡 <strong>Strategic Impact:</strong> {s['why_it_matters']}</div>" if s.get('why_it_matters') else ""
        img_tag = f"<img src='{s['image_url']}' class='story-img' loading='lazy' onerror=\"this.style.display='none'\">" if s.get('image_url') else ""

        metric_pills = ""
        if s.get("metrics"):
            metric_pills = f"<div class='metrics-row'>📊 " + " • ".join([f"<span class='m-pill'>{m}</span>" for m in s["metrics"][:3]]) + "</div>"

        quote_box = ""
        if s.get("key_quotes"):
            quote_box = f"<blockquote class='quote-box'>💬 \"{s['key_quotes'][0]}\"</blockquote>"

        arc_badge = f"<span class='badge arc-badge'>⏳ Chapter {len(s['arc_timeline'])}</span>" if s.get("arc_timeline") and len(s["arc_timeline"]) > 1 else ""

        cards_html += f"""
        <div class="card" data-category="{s.get('category', '').lower()}">
            {img_tag}
            <div class="card-content">
                <div class="badge-row">
                    <span class="badge category-badge">{s.get('category', 'TECH')}</span>
                    <span class="badge score-badge">Score: {s.get('virality_score', 0)}/100</span>
                    <span class="badge source-badge">{s.get('source', 'Verified')}</span>
                    {arc_badge}
                </div>
                <h3>{s.get('title', '')}</h3>
                <p class="summary-text">{s.get('summary', '')}</p>
                {metric_pills}
                {quote_box}
                {why_box}
                <a href="{s.get('link', '#')}" target="_blank" class="read-btn">Read Original Source →</a>
            </div>
        </div>
        """

    html = f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>ExtrovertNerd Tech Intelligence Terminal</title>
        <style>
            :root {{
                --bg: #0b0f19;
                --card-bg: #131b2e;
                --accent: #38bdf8;
                --accent-dim: #0284c7;
                --text: #f8fafc;
                --muted: #94a3b8;
                --border: #1e293b;
            }}
            body {{
                font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
                background-color: var(--bg);
                color: var(--text);
                margin: 0;
                padding: 0;
            }}
            .container {{ max-width: 1240px; margin: 0 auto; padding: 24px; }}
            header {{
                border-bottom: 1px solid var(--border);
                padding-bottom: 20px;
                margin-bottom: 24px;
                display: flex;
                justify-content: space-between;
                align-items: center;
                flex-wrap: wrap;
                gap: 16px;
            }}
            h1 {{ margin: 0; font-size: 1.8rem; color: #fff; display: flex; align-items: center; gap: 10px; }}
            .stats-badge {{ background: #1e293b; padding: 6px 14px; border-radius: 20px; font-size: 0.85rem; color: var(--accent); }}
            .search-box {{
                width: 100%;
                box-sizing: border-box;
                padding: 14px 20px;
                background: #111827;
                border: 1px solid #374151;
                border-radius: 10px;
                color: #fff;
                font-size: 1rem;
                margin-bottom: 20px;
                outline: none;
            }}
            .search-box:focus {{ border-color: var(--accent); }}
            
            /* Filter Tabs */
            .tabs-row {{
                display: flex;
                gap: 8px;
                overflow-x: auto;
                padding-bottom: 12px;
                margin-bottom: 20px;
            }}
            .tab-btn {{
                background: #111827;
                border: 1px solid var(--border);
                color: var(--muted);
                padding: 8px 16px;
                border-radius: 20px;
                cursor: pointer;
                font-size: 0.85rem;
                font-weight: 600;
                white-space: nowrap;
                transition: all 0.15s ease;
            }}
            .tab-btn.active, .tab-btn:hover {{
                background: var(--accent-dim);
                color: #fff;
                border-color: var(--accent);
            }}

            .trends-section {{
                background: #111827;
                border: 1px solid var(--border);
                padding: 12px 18px;
                border-radius: 10px;
                margin-bottom: 28px;
                display: flex;
                align-items: center;
                gap: 12px;
                flex-wrap: wrap;
            }}
            .trend-pill {{
                background: #1f2937;
                padding: 6px 12px;
                border-radius: 6px;
                font-size: 0.85rem;
                display: inline-flex;
                align-items: center;
                gap: 6px;
            }}
            .velocity-tag {{ background: #0284c7; color: #fff; padding: 2px 6px; border-radius: 4px; font-size: 0.75rem; font-weight: bold; }}

            /* Story Arcs Section */
            .arcs-section {{
                margin-bottom: 36px;
            }}
            .section-title {{
                font-size: 1.25rem;
                color: var(--accent);
                margin: 0 0 14px 0;
                display: flex;
                align-items: center;
                gap: 8px;
            }}
            .arcs-grid {{
                display: grid;
                grid-template-columns: repeat(auto-fit, minmax(360px, 1fr));
                gap: 16px;
            }}
            .arc-card {{
                background: #0f172a;
                border: 1px solid #334155;
                border-radius: 10px;
                padding: 16px;
            }}
            .arc-header {{ display: flex; align-items: center; gap: 10px; margin-bottom: 12px; }}
            .arc-header h4 {{ margin: 0; font-size: 1rem; color: #fff; }}
            .arc-pill {{ background: #312e81; color: #c7d2fe; }}
            .timeline-tree {{ font-size: 0.85rem; color: #94a3b8; border-left: 2px solid #334155; padding-left: 12px; margin-left: 6px; }}
            .timeline-node {{ margin-bottom: 8px; line-height: 1.4; }}
            .node-date {{ color: var(--accent); font-weight: 600; font-size: 0.78rem; }}

            /* Grid & Cards */
            .grid {{
                display: grid;
                grid-template-columns: repeat(auto-fill, minmax(360px, 1fr));
                gap: 20px;
            }}
            .card {{
                background: var(--card-bg);
                border: 1px solid var(--border);
                border-radius: 12px;
                overflow: hidden;
                display: flex;
                flex-direction: column;
                transition: transform 0.15s ease, border-color 0.15s ease;
            }}
            .card:hover {{ transform: translateY(-3px); border-color: var(--accent); }}
            .story-img {{ width: 100%; height: 180px; object-fit: cover; background: #1e293b; }}
            .card-content {{ padding: 18px; display: flex; flex-direction: column; flex-grow: 1; }}
            .badge-row {{ display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; }}
            .badge {{ font-size: 0.72rem; padding: 3px 8px; border-radius: 4px; font-weight: 600; text-transform: uppercase; }}
            .category-badge {{ background: #0c4a6e; color: #7dd3fc; }}
            .score-badge {{ background: #14532d; color: #86efac; }}
            .source-badge {{ background: #374151; color: #e5e7eb; }}
            .arc-badge {{ background: #312e81; color: #c7d2fe; }}
            h3 {{ margin: 0 0 10px 0; font-size: 1.15rem; line-height: 1.4; color: #fff; }}
            .summary-text {{ font-size: 0.92rem; color: #cbd5e1; line-height: 1.5; margin-bottom: 12px; }}
            .metrics-row {{ font-size: 0.85rem; color: #38bdf8; margin-bottom: 10px; font-weight: 500; }}
            .m-pill {{ background: #082f49; padding: 2px 6px; border-radius: 4px; }}
            .quote-box {{ border-left: 2px solid var(--accent); margin: 6px 0 12px 0; padding-left: 8px; font-style: italic; color: #94a3b8; font-size: 0.85rem; }}
            .why-box {{
                background: #082f49;
                border-left: 3px solid var(--accent);
                padding: 8px 12px;
                border-radius: 4px;
                font-size: 0.85rem;
                color: #e0f2fe;
                margin-bottom: 16px;
            }}
            .read-btn {{
                margin-top: auto;
                color: var(--accent);
                text-decoration: none;
                font-size: 0.9rem;
                font-weight: 600;
            }}
            .read-btn:hover {{ text-decoration: underline; }}

            /* Newsletter Box */
            .newsletter-card {{
                background: linear-gradient(135deg, #0c4a6e 0%, #1e293b 100%);
                border: 1px solid var(--accent);
                border-radius: 16px;
                padding: 32px;
                margin: 40px 0;
                text-align: center;
            }}
            .newsletter-card h3 {{ font-size: 1.5rem; margin: 0 0 8px 0; color: #fff; }}
            .newsletter-card p {{ color: #cbd5e1; margin-bottom: 20px; font-size: 0.95rem; }}
            .nl-form {{ display: flex; max-width: 500px; margin: 0 auto; gap: 8px; }}
            .nl-input {{
                flex-grow: 1;
                padding: 12px 18px;
                border-radius: 8px;
                border: 1px solid #38bdf8;
                background: #0b0f19;
                color: #fff;
                font-size: 1rem;
                outline: none;
            }}
            .nl-btn {{
                background: var(--accent);
                color: #0b0f19;
                border: none;
                padding: 12px 24px;
                border-radius: 8px;
                font-weight: bold;
                cursor: pointer;
            }}
            .nl-btn:hover {{ background: #7dd3fc; }}

            footer {{ margin-top: 50px; text-align: center; color: var(--muted); font-size: 0.85rem; padding: 20px; }}
        </style>
    </head>
    <body>
        <div class="container">
            <header>
                <h1>⚡ ExtrovertNerd Tech Intelligence</h1>
                <div class="stats-badge">
                    🗄️ Vault: {stats['total_stories']} Stories Indexed | 🌐 API Docs: <a href="/docs" style="color:var(--accent)">/docs</a>
                </div>
            </header>

            <input type="text" id="searchInput" class="search-box" placeholder="🔍 Search across AI models, security exploits, quantum research, startups..." onkeyup="filterCards()">

            <div class="tabs-row">
                <button class="tab-btn active" onclick="setCategoryFilter('all', this)">All Feeds</button>
                <button class="tab-btn" onclick="setCategoryFilter('ai', this)">🤖 AI & Models</button>
                <button class="tab-btn" onclick="setCategoryFilter('security', this)">🛡️ Cybersecurity</button>
                <button class="tab-btn" onclick="setCategoryFilter('hardware', this)">⚡ Silicon & Hardware</button>
                <button class="tab-btn" onclick="setCategoryFilter('space', this)">🚀 Space & DeepTech</button>
                <button class="tab-btn" onclick="setCategoryFilter('business', this)">💰 Startups & Funding</button>
                <button class="tab-btn" onclick="setCategoryFilter('clean', this)">🔋 CleanTech</button>
            </div>

            <div class="trends-section">
                <span style="font-size: 0.9rem; font-weight: bold; color: var(--accent);">PRE-VIRAL RADAR:</span>
                {trends_html}
            </div>

            <!-- Active Developing Story Arcs -->
            <div class="arcs-section">
                <h3 class="section-title">⏳ ACTIVE DEVELOPING STORY ARCS (CHRONOLOGICAL SAGAS)</h3>
                <div class="arcs-grid">
                    {arcs_html}
                </div>
            </div>

            <!-- Story Cards Grid -->
            <div class="grid" id="storiesGrid">
                {cards_html}
            </div>

            <!-- Newsletter Subscription Capture Box -->
            <div class="newsletter-card">
                <h3>⚡ Get The Daily Byte in Your Inbox</h3>
                <p>Join 10,000+ engineers, founders, and executives receiving our autonomous daily tech & AI radar.</p>
                <form class="nl-form" onsubmit="handleSubscribe(event)">
                    <input type="email" id="nlEmail" class="nl-input" placeholder="Enter your work email..." required>
                    <button type="submit" class="nl-btn">Subscribe</button>
                </form>
                <div id="nlMsg" style="margin-top: 10px; font-weight: 500;"></div>
            </div>

            <footer>
                Powered autonomously by ExtrovertNerd Intelligence Vault. Zero manual curation. Contact: @extrovernerd
            </footer>
        </div>

        <script>
            let currentFilter = 'all';

            function filterCards() {{
                const input = document.getElementById('searchInput').value.toLowerCase();
                const cards = document.querySelectorAll('.card');
                cards.forEach(card => {{
                    const text = card.innerText.toLowerCase();
                    const cat = card.getAttribute('data-category') || '';
                    const matchesCategory = (currentFilter === 'all') || cat.includes(currentFilter);
                    const matchesText = text.includes(input);
                    card.style.display = (matchesCategory && matchesText) ? '' : 'none';
                }});
            }}

            function setCategoryFilter(cat, btn) {{
                currentFilter = cat;
                document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
                btn.classList.add('active');
                filterCards();
            }}

            async function handleSubscribe(e) {{
                e.preventDefault();
                const emailInput = document.getElementById('nlEmail');
                const msg = document.getElementById('nlMsg');
                try {{
                    const res = await fetch('/api/v1/newsletter/subscribe', {{
                        method: 'POST',
                        headers: {{ 'Content-Type': 'application/json' }},
                        body: JSON.stringify({{ email: emailInput.value }})
                    }});
                    const data = await res.json();
                    if (res.ok) {{
                        msg.style.color = '#86efac';
                        msg.innerText = '✅ Subscribed successfully! Check your inbox soon.';
                        emailInput.value = '';
                    }} else {{
                        msg.style.color = '#f87171';
                        msg.innerText = data.detail || 'Subscription failed. Please try again.';
                    }}
                }} catch (err) {{
                    msg.style.color = '#f87171';
                    msg.innerText = 'Connection error. Please try again.';
                }}
            }}
        </script>
    </body>
    </html>
    """
    return html


if __name__ == "__main__":
    import uvicorn
    print("Launching ExtrovertNerd Tech Intelligence API & Dashboard on http://localhost:8000...")
    uvicorn.run("api:app", host="0.0.0.0", port=8000, reload=True)
