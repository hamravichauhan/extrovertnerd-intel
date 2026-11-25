import os
import sqlite3
from typing import List, Optional
from fastapi import FastAPI, Query, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from vault import get_db_connection, get_vault_stats, list_recent_arcs, get_story_arc
from velocity import compute_trend_velocity, get_pre_viral_alerts
from platforms.telegram_pro.bot_gateway import process_webhook_update

app = FastAPI(
    title="Antigravity Tech Intelligence API",
    description="Autonomous multi-platform tech intelligence, trend velocity, and search engine.",
    version="2.0.0"
)

# Enable CORS for external web frontend integration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/v1/stats")
def api_stats():
    """Returns database vault statistics and category distribution."""
    return get_vault_stats()


@app.get("/api/v1/feed")
def api_feed(
    domain: Optional[str] = Query(None, description="Filter by category/domain"),
    entity: Optional[str] = Query(None, description="Filter by primary entity (e.g. Nvidia, OpenAI)"),
    event_type: Optional[str] = Query(None, description="Filter by event type (e.g. SECURITY_INCIDENT, PRODUCT_LAUNCH)"),
    min_score: int = Query(0, ge=0, le=100, description="Minimum virality score"),
    limit: int = Query(25, ge=1, le=100),
    hours: int = Query(72, ge=1, le=720)
):
    """Fetches high-signal stories filtered by domain, entity, event type, and virality score."""
    conn = get_db_connection()
    cursor = conn.cursor()

    query = """
        SELECT id, title, summary, link, source, category, virality_score,
               image_url, harvested_at, tier, why_it_matters,
               primary_entity, event_type, urgency, key_people, tech_tags,
               executive_impact, key_developments
        FROM stories
        WHERE virality_score >= ?
    """
    params = [min_score]

    if domain and domain.upper() != "ALL":
        query += " AND category LIKE ?"
        params.append(f"%{domain}%")

    if entity:
        query += " AND primary_entity LIKE ?"
        params.append(f"%{entity}%")

    if event_type:
        query += " AND event_type = ?"
        params.append(event_type.upper())

    query += " ORDER BY virality_score DESC, harvested_at DESC LIMIT ?"
    params.append(limit)

    cursor.execute(query, params)
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return {"count": len(rows), "stories": rows}


@app.get("/api/v1/search")
def api_search(q: str = Query(..., min_length=2, description="Search keyword"), limit: int = 25):
    """Full-text search across titles, summaries, and why-it-matters takeaways."""
    conn = get_db_connection()
    cursor = conn.cursor()

    search_term = f"%{q.strip()}%"
    cursor.execute("""
        SELECT id, title, summary, link, source, category, virality_score,
               image_url, harvested_at, why_it_matters
        FROM stories
        WHERE title LIKE ? OR summary LIKE ? OR why_it_matters LIKE ?
        ORDER BY virality_score DESC LIMIT ?
    """, (search_term, search_term, search_term, limit))

    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return {"query": q, "count": len(rows), "results": rows}


@app.get("/api/v1/trending")
def api_trending(limit: int = 15):
    """Returns real-time pre-viral velocity trends and surging topics."""
    trends = compute_trend_velocity()
    alerts = get_pre_viral_alerts(limit=5)
    return {
        "pre_viral_alerts": alerts,
        "trending_topics": trends[:limit]
    }


@app.get("/api/v1/domains")
def api_domains():
    """Lists all available technical domains with active story counts."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT category, COUNT(*) as count FROM stories GROUP BY category ORDER BY count DESC")
    domains = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return {"domains": domains}


@app.get("/api/v1/arcs")
def api_story_arcs(limit: int = 10):
    """Returns active multi-chapter developing story arcs with full chronological timelines."""
    arcs = list_recent_arcs(limit=limit)
    return {"count": len(arcs), "arcs": arcs}


@app.get("/api/v1/arcs/{arc_id}")
def api_story_arc_detail(arc_id: str):
    """Fetches a specific story arc and its chronological timeline."""
    arc = get_story_arc(arc_id)
    if not arc:
        raise HTTPException(status_code=404, detail="Story arc not found")
    return arc


@app.post("/api/v1/telegram/webhook")
async def telegram_webhook(payload: dict):
    """Secure webhook endpoint for Telegram Pro Gateway Bot."""
    try:
        process_webhook_update(payload)
        return {"status": "ok"}
    except Exception as e:
        return {"status": "error", "message": "processing_failed"}


# ============================================================
#  PRODUCT A: INTERACTIVE SEARCHABLE WEB DASHBOARD
# ============================================================
@app.get("/", response_class=HTMLResponse)
def web_dashboard():
    """Renders Product A: The Live Searchable Tech Intelligence Dashboard."""
    stats = get_vault_stats()
    trends = compute_trend_velocity()[:6]

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, title, summary, link, source, category, virality_score,
               image_url, why_it_matters
        FROM stories
        ORDER BY virality_score DESC, harvested_at DESC
        LIMIT 20
    """)
    top_stories = [dict(r) for r in cursor.fetchall()]
    conn.close()

    # Build Trends HTML pills
    trends_html = ""
    for t in trends:
        trends_html += f"""
        <span class="trend-pill">
            {t['status']} <strong>{t['keyword']}</strong>
            <span class="velocity-tag">{t['velocity_ratio']}x</span>
        </span>
        """

    # Build Stories HTML
    stories_html = ""
    for s in top_stories:
        why_box = f"<div class='why-box'>💡 <strong>Strategic Impact:</strong> {s['why_it_matters']}</div>" if s.get('why_it_matters') else ""
        img_tag = f"<img src='{s['image_url']}' class='story-img' loading='lazy' onerror=\"this.style.display='none'\">" if s.get('image_url') else ""

        stories_html += f"""
        <div class="card">
            {img_tag}
            <div class="card-content">
                <div class="badge-row">
                    <span class="badge category-badge">{s['category']}</span>
                    <span class="badge score-badge">Score: {s['virality_score']}/100</span>
                    <span class="badge source-badge">{s['source']}</span>
                </div>
                <h3>{s['title']}</h3>
                <p class="summary-text">{s['summary']}</p>
                {why_box}
                <a href="{s['link']}" target="_blank" class="read-btn">Read Original Source →</a>
            </div>
        </div>
        """

    html = f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Antigravity Tech Intelligence Terminal</title>
        <style>
            :root {{
                --bg: #0b0f19;
                --card-bg: #131b2e;
                --accent: #38bdf8;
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
            .container {{
                max-width: 1200px;
                margin: 0 auto;
                padding: 24px;
            }}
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
                margin-bottom: 24px;
                outline: none;
            }}
            .search-box:focus {{ border-color: var(--accent); }}
            .trends-section {{
                background: #111827;
                border: 1px solid var(--border);
                padding: 14px 18px;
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
            .grid {{
                display: grid;
                grid-template-columns: repeat(auto-fill, minmax(350px, 1fr));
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
            h3 {{ margin: 0 0 10px 0; font-size: 1.15rem; line-height: 1.4; color: #fff; }}
            .summary-text {{ font-size: 0.92rem; color: #cbd5e1; line-height: 1.5; margin-bottom: 14px; }}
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
            footer {{ margin-top: 50px; text-align: center; color: var(--muted); font-size: 0.85rem; padding: 20px; }}
        </style>
    </head>
    <body>
        <div class="container">
            <header>
                <h1>⚡ Antigravity Tech Intelligence</h1>
                <div class="stats-badge">
                    🗄️ Vault: {stats['total_stories']} Stories Indexed | 🌐 Live Rest API: <a href="/docs" style="color:var(--accent)">/docs</a>
                </div>
            </header>

            <input type="text" id="searchInput" class="search-box" placeholder="🔍 Search across AI models, security exploits, quantum research, startups..." onkeyup="filterCards()">

            <div class="trends-section">
                <span style="font-size: 0.9rem; font-weight: bold; color: var(--accent);">PRE-VIRAL RADAR:</span>
                {trends_html}
            </div>

            <div class="grid" id="storiesGrid">
                {stories_html}
            </div>

            <footer>
                Powered autonomously by Antigravity Intelligence Vault. Zero manual curation.
            </footer>
        </div>

        <script>
            function filterCards() {{
                const input = document.getElementById('searchInput').value.toLowerCase();
                const cards = document.querySelectorAll('.card');
                cards.forEach(card => {{
                    const text = card.innerText.toLowerCase();
                    card.style.display = text.includes(input) ? '' : 'none';
                }});
            }}
        </script>
    </body>
    </html>
    """
    return html


if __name__ == "__main__":
    import uvicorn
    print("Launching Antigravity Tech Intelligence API & Dashboard on http://localhost:8000...")
    uvicorn.run("api:app", host="0.0.0.0", port=8000, reload=True)
