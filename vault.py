import os
import re
import json
import html
import time
import fcntl
import sqlite3
import tempfile
import threading
import contextlib
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from config import DATA_DIR, get_deterministic_id

DB_PATH = os.path.join(DATA_DIR, "tech_vault.db")
_VAULT_INIT_LOCK = threading.Lock()
_VAULT_INITIALIZED_PATH: Optional[str] = None
_VAULT_STATS_CACHE: Dict[str, Any] = {"ts": 0.0, "db_path": None, "data": None}


def invalidate_vault_stats_cache() -> None:
    _VAULT_STATS_CACHE["ts"] = 0.0
    _VAULT_STATS_CACHE["data"] = None


def get_db_connection():
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=15000;")
        conn.execute("PRAGMA temp_store=MEMORY;")
        conn.execute("PRAGMA cache_size=-16000;")
    except sqlite3.OperationalError:
        pass
    return conn


@contextlib.contextmanager
def db_connection():
    """Context manager guaranteeing SQLite connection closure on normal exit or exception."""
    conn = get_db_connection()
    try:
        yield conn
    finally:
        try:
            conn.close()
        except Exception:
            pass


def init_vault():
    """Initializes the permanent intelligence database (once per DB_PATH)."""
    global _VAULT_INITIALIZED_PATH
    if _VAULT_INITIALIZED_PATH == DB_PATH and os.path.exists(DB_PATH):
        return
    with _VAULT_INIT_LOCK:
        if _VAULT_INITIALIZED_PATH == DB_PATH and os.path.exists(DB_PATH):
            return
        _init_vault_impl()
        _VAULT_INITIALIZED_PATH = DB_PATH


def _init_vault_impl():
    conn = get_db_connection()
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA mmap_size=67108864;")
    except sqlite3.OperationalError:
        pass
    cursor = conn.cursor()

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS stories (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        summary TEXT,
        link TEXT,
        source TEXT,
        category TEXT,
        virality_score INTEGER DEFAULT 0,
        image_url TEXT,
        image_path TEXT,
        harvested_at TEXT NOT NULL,
        tier TEXT DEFAULT 'ARCHIVE',
        cluster_id TEXT,
        why_it_matters TEXT,
        raw_json TEXT,
        primary_entity TEXT,
        event_type TEXT,
        urgency TEXT,
        key_people TEXT,
        tech_tags TEXT,
        executive_impact TEXT,
        key_developments TEXT,
        arc_id TEXT,
        arc_timeline TEXT,
        metrics TEXT,
        key_quotes TEXT
    );
    """)

    # Safe dynamic column migrations for existing databases
    for col, col_type in [
        ("primary_entity", "TEXT"),
        ("event_type", "TEXT"),
        ("urgency", "TEXT"),
        ("key_people", "TEXT"),
        ("tech_tags", "TEXT"),
        ("executive_impact", "TEXT"),
        ("key_developments", "TEXT"),
        ("arc_id", "TEXT"),
        ("arc_timeline", "TEXT"),
        ("metrics", "TEXT"),
        ("key_quotes", "TEXT")
    ]:
        try:
            cursor.execute(f"ALTER TABLE stories ADD COLUMN {col} {col_type};")
        except sqlite3.OperationalError:
            pass  # Column already exists

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS story_arcs (
        arc_id TEXT PRIMARY KEY,
        arc_title TEXT NOT NULL,
        primary_entity TEXT,
        event_type TEXT,
        first_seen TEXT NOT NULL,
        last_updated TEXT NOT NULL,
        chapter_count INTEGER DEFAULT 1,
        summary_arc TEXT,
        timeline_json TEXT
    );
    """)

    cursor.execute("""
    CREATE INDEX IF NOT EXISTS idx_stories_category ON stories(category);
    """)
    cursor.execute("""
    CREATE INDEX IF NOT EXISTS idx_stories_score ON stories(virality_score DESC);
    """)
    cursor.execute("""
    CREATE INDEX IF NOT EXISTS idx_stories_harvested ON stories(harvested_at DESC);
    """)
    cursor.execute("""
    CREATE INDEX IF NOT EXISTS idx_stories_entity ON stories(primary_entity);
    """)
    cursor.execute("""
    CREATE INDEX IF NOT EXISTS idx_stories_event ON stories(event_type);
    """)
    cursor.execute("""
    CREATE INDEX IF NOT EXISTS idx_stories_arc ON stories(arc_id);
    """)
    cursor.execute("""
    CREATE INDEX IF NOT EXISTS idx_arcs_entity ON story_arcs(primary_entity);
    """)
    cursor.execute("""
    CREATE INDEX IF NOT EXISTS idx_arcs_updated ON story_arcs(last_updated DESC);
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS story_embeddings (
        story_id TEXT PRIMARY KEY,
        embedding BLOB NOT NULL,
        created_at TEXT NOT NULL
    );
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS story_ai_cache (
        story_id TEXT NOT NULL,
        cache_key TEXT NOT NULL,
        response_text TEXT NOT NULL,
        model_name TEXT,
        created_at TEXT NOT NULL,
        PRIMARY KEY (story_id, cache_key)
    );
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS trends_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        keyword TEXT NOT NULL,
        frequency INTEGER DEFAULT 1,
        source TEXT,
        first_seen TEXT,
        last_seen TEXT
    );
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS subscribers (
        email TEXT PRIMARY KEY,
        subscribed_at TEXT NOT NULL,
        status TEXT DEFAULT 'ACTIVE',
        tier TEXT DEFAULT 'FREE',
        cadence TEXT DEFAULT 'daily',
        topics_json TEXT DEFAULT '["ALL"]'
    );
    """)
    for col, col_def in [("cadence", "TEXT DEFAULT 'daily'"), ("topics_json", "TEXT DEFAULT '[\"ALL\"]'")]:
        try:
            cursor.execute(f"ALTER TABLE subscribers ADD COLUMN {col} {col_def};")
        except sqlite3.OperationalError:
            pass

    # FTS5 Full-Text Search index for sub-millisecond search
    try:
        cursor.execute("""
        CREATE VIRTUAL TABLE IF NOT EXISTS stories_fts USING fts5(
            id UNINDEXED,
            title,
            summary,
            why_it_matters,
            primary_entity,
            content='stories',
            content_rowid='rowid'
        );
        """)
        cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS stories_ai AFTER INSERT ON stories BEGIN
            INSERT INTO stories_fts(rowid, id, title, summary, why_it_matters, primary_entity)
            VALUES (new.rowid, new.id, COALESCE(new.title, ''), COALESCE(new.summary, ''), COALESCE(new.why_it_matters, ''), COALESCE(new.primary_entity, ''));
        END;
        """)
        cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS stories_ad AFTER DELETE ON stories BEGIN
            INSERT INTO stories_fts(stories_fts, rowid, id, title, summary, why_it_matters, primary_entity)
            VALUES ('delete', old.rowid, old.id, COALESCE(old.title, ''), COALESCE(old.summary, ''), COALESCE(old.why_it_matters, ''), COALESCE(old.primary_entity, ''));
        END;
        """)
        cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS stories_au AFTER UPDATE ON stories BEGIN
            INSERT INTO stories_fts(stories_fts, rowid, id, title, summary, why_it_matters, primary_entity)
            VALUES ('delete', old.rowid, old.id, COALESCE(old.title, ''), COALESCE(old.summary, ''), COALESCE(old.why_it_matters, ''), COALESCE(old.primary_entity, ''));
            INSERT INTO stories_fts(rowid, id, title, summary, why_it_matters, primary_entity)
            VALUES (new.rowid, new.id, COALESCE(new.title, ''), COALESCE(new.summary, ''), COALESCE(new.why_it_matters, ''), COALESCE(new.primary_entity, ''));
        END;
        """)
        cursor.execute("SELECT COUNT(*) FROM stories;")
        stories_count = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM stories_fts_docsize;")
        fts_indexed_count = cursor.fetchone()[0]
        if stories_count != fts_indexed_count:
            cursor.execute("INSERT INTO stories_fts(stories_fts) VALUES('rebuild');")
    except sqlite3.OperationalError:
        pass

    conn.commit()
    conn.close()


_DEDUPE_STOPWORDS = {
    "the", "a", "an", "and", "or", "for", "to", "of", "in", "on", "with", "at",
    "by", "from", "as", "is", "are", "was", "were", "be", "its", "it", "this",
    "that", "new", "how", "why", "what", "will", "can", "into", "over", "after",
}


def _title_tokens(title: str) -> set:
    words = re.findall(r"[a-z0-9]+", html.unescape((title or "").lower()))
    return {w for w in words if len(w) >= 3 and w not in _DEDUPE_STOPWORDS}


def _clean_pub(raw_src: str, link: str) -> str:
    try:
        from morning_pulse_engine import get_clean_publisher_name
        return get_clean_publisher_name(raw_src or "", link or "")
    except Exception:
        return (raw_src or "External Wire").strip()


def _dedupe_story_rows(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Deduplicates exact links/titles AND near-duplicate headlines from multiple outlets.
    Keeps the single highest-ranked story and merges all covering sources into `source`
    and `convergence_count`.
    """
    seen_links = set()
    seen_titles = set()
    clusters: List[Dict[str, Any]] = []  # [{"row": dict, "tokens": set, "sources": list}]

    for r in rows:
        link_key = (r.get("link") or "").strip().lower()
        title_key = html.unescape((r.get("title") or "").strip().lower())
        if link_key and link_key in seen_links:
            continue

        pub = _clean_pub(str(r.get("source") or ""), str(r.get("link") or ""))
        tokens = _title_tokens(r.get("title") or "")

        matched_cluster = None
        if title_key and title_key in seen_titles:
            for cl in clusters:
                if html.unescape((cl["row"].get("title") or "").strip().lower()) == title_key:
                    matched_cluster = cl
                    break
        elif len(tokens) >= 3:
            for cl in clusters:
                other = cl["tokens"]
                if not other:
                    continue
                inter = len(tokens & other)
                union = len(tokens | other)
                if union > 0 and (inter / union >= 0.55 or (inter >= 4 and inter / min(len(tokens), len(other)) >= 0.7)):
                    matched_cluster = cl
                    break

        if matched_cluster is not None:
            if pub and pub not in matched_cluster["sources"]:
                matched_cluster["sources"].append(pub)
            if link_key:
                seen_links.add(link_key)
            continue

        row_copy = dict(r)
        if link_key:
            seen_links.add(link_key)
        if title_key:
            seen_titles.add(title_key)

        initial_sources = []
        raw_covered = str(row_copy.get("covered_by") or "").strip()
        if raw_covered:
            for part in re.split(r"[,·|]+", raw_covered):
                p = part.strip()
                if p and p not in initial_sources:
                    initial_sources.append(p)
        if pub and pub not in initial_sources:
            initial_sources.insert(0, pub)

        clusters.append({
            "row": row_copy,
            "tokens": tokens,
            "sources": initial_sources or ["External Wire"],
        })

    unique = []
    for cl in clusters:
        row_out = cl["row"]
        sources = cl["sources"]
        row_out["source"] = " · ".join(sources[:5]) + (f" (+{len(sources)-5})" if len(sources) > 5 else "")
        row_out["covered_by"] = ", ".join(sources)
        existing_conv = int(row_out.get("convergence_count") or 1)
        row_out["convergence_count"] = max(existing_conv, len(sources))
        unique.append(row_out)
    return unique


def search_stories_fts(query: str, limit: int = 25) -> List[Dict[str, Any]]:
    """Executes BM25-ranked FTS5 search with safe LIKE fallback."""
    init_vault()
    conn = get_db_connection()
    cursor = conn.cursor()
    clean_q = query.strip()
    tokens = []
    for raw_tok in clean_q.split():
        sanitized = re.sub(r'["\'()*:^]+', "", raw_tok).strip()
        if sanitized:
            tokens.append(sanitized)

    rows = []
    if tokens:
        fts_expr = " AND ".join(f'"{t}"' for t in tokens)
        try:
            cursor.execute("""
                SELECT s.* FROM stories s
                JOIN stories_fts f ON s.rowid = f.rowid
                WHERE stories_fts MATCH ?
                ORDER BY bm25(stories_fts), s.virality_score DESC, s.harvested_at DESC
                LIMIT ?
            """, (fts_expr, limit))
            rows = [dict(r) for r in cursor.fetchall()]
        except sqlite3.OperationalError:
            rows = []

    if not rows:
        term = f"%{clean_q}%"
        cursor.execute("""
            SELECT * FROM stories
            WHERE title LIKE ? OR summary LIKE ? OR why_it_matters LIKE ? OR primary_entity LIKE ?
            ORDER BY virality_score DESC, harvested_at DESC LIMIT ?
        """, (term, term, term, term, limit))
        rows = [dict(r) for r in cursor.fetchall()]

    # Hybrid Semantic Fallback / Augmentation
    try:
        from semantic_engine import semantic_search_candidates
        sem_hits = semantic_search_candidates(clean_q, conn, limit=limit, min_sim=0.48)
        if sem_hits:
            existing_ids = {str(r.get("id", "")) for r in rows}
            missing_ids = [sid for sid, _ in sem_hits if sid not in existing_ids]
            if missing_ids:
                placeholders = ",".join("?" for _ in missing_ids)
                sem_rows = conn.execute(
                    f"SELECT * FROM stories WHERE id IN ({placeholders})",
                    missing_ids,
                ).fetchall()
                by_id = {str(r["id"]): dict(r) for r in sem_rows}
                for sid in missing_ids:
                    if sid in by_id:
                        rows.append(by_id[sid])
    except Exception:
        pass

    conn.close()
    return _dedupe_story_rows(rows)[:limit]


def save_stories_to_vault(stories: List[Dict[str, Any]]) -> Dict[str, int]:
    """
    Saves 100% of harvested stories permanently.
    Prevents duplicates while updating scores and metadata.
    """
    if not stories:
        return {"inserted": 0, "updated": 0, "total": 0}

    init_vault()
    conn = get_db_connection()
    cursor = conn.cursor()

    now_iso = datetime.now().isoformat()
    inserted_count = 0
    updated_count = 0

    for story in stories:
        link = str(story.get("link", "") or "").strip()
        raw_title = story.get("title", "").strip()
        title = html.unescape(html.unescape(raw_title))
        if not title or not link.lower().startswith(("http://", "https://")):
            continue
        summary = html.unescape(html.unescape(story.get("summary", "")))
        from collectors import is_consumer_noise, finalize_complete_summary
        if is_consumer_noise(title, summary):
            continue
        summary = finalize_complete_summary(summary, title=title)
        story["summary"] = summary

        sid = str(story.get("id") or get_deterministic_id(link or title))
        source = story.get("source", "Verified Source")
        category = story.get("category", "Tech & Web Culture")
        score = int(story.get("virality_score", story.get("score", 0)))
        image_url = story.get("image_url", "")
        image_path = story.get("image_path", "")
        tier = story.get("tier", "ARCHIVE")
        cluster_id = story.get("cluster_id", "")
        why_it_matters = story.get("why_it_matters", "")
        primary_entity = story.get("primary_entity", "Technology Ecosystem")
        event_type = story.get("event_type", "INDUSTRY_ANALYSIS")
        urgency = story.get("urgency", "STANDARD")
        key_people_json = json.dumps(story.get("key_people", []), ensure_ascii=False)
        tech_tags_json = json.dumps(story.get("tech_tags", []), ensure_ascii=False)
        exec_impact_json = json.dumps(story.get("executive_impact", {}), ensure_ascii=False)
        key_devs_json = json.dumps(story.get("key_developments", []), ensure_ascii=False)
        metrics_json = json.dumps(story.get("metrics", []), ensure_ascii=False)
        quotes_json = json.dumps(story.get("key_quotes", []), ensure_ascii=False)
        arc_id = story.get("arc_id")
        arc_timeline_json = json.dumps(story.get("arc_timeline", []), ensure_ascii=False) if story.get("arc_timeline") else None
        raw_payload = {
            k: v for k, v in story.items()
            if not str(k).startswith("_") and k not in ("raw_text", "content", "full_text")
        }
        raw_payload["summary"] = summary
        raw_json = json.dumps(raw_payload, ensure_ascii=False)

        cursor.execute("SELECT id FROM stories WHERE id = ? OR link = ? LIMIT 1", (sid, link))
        existing = cursor.fetchone()

        if existing:
            sid = existing["id"]
            cursor.execute("""
                UPDATE stories
                SET title = ?,
                    summary = ?,
                    link = CASE WHEN COALESCE(link, '') NOT LIKE 'http%' THEN ? ELSE link END,
                    virality_score = MAX(virality_score, ?),
                    tier = CASE WHEN ? = 'TOP_10' THEN 'TOP_10' ELSE tier END,
                    image_path = COALESCE(?, image_path),
                    why_it_matters = COALESCE(NULLIF(?, ''), why_it_matters),
                    primary_entity = COALESCE(?, primary_entity),
                    event_type = COALESCE(?, event_type),
                    urgency = COALESCE(?, urgency),
                    key_people = COALESCE(?, key_people),
                    tech_tags = COALESCE(?, tech_tags),
                    executive_impact = COALESCE(?, executive_impact),
                    key_developments = COALESCE(?, key_developments),
                    arc_id = COALESCE(?, arc_id),
                    arc_timeline = COALESCE(?, arc_timeline),
                    metrics = COALESCE(?, metrics),
                    key_quotes = COALESCE(?, key_quotes),
                    harvested_at = ?
                WHERE id = ?
            """, (
                title, summary, link,
                score, tier, image_path, why_it_matters,
                primary_entity, event_type, urgency,
                key_people_json, tech_tags_json, exec_impact_json, key_devs_json,
                arc_id, arc_timeline_json,
                metrics_json, quotes_json,
                now_iso,
                sid
            ))
            updated_count += 1
        else:
            cursor.execute("""
                INSERT INTO stories (
                    id, title, summary, link, source, category,
                    virality_score, image_url, image_path, harvested_at,
                    tier, cluster_id, why_it_matters, raw_json,
                    primary_entity, event_type, urgency,
                    key_people, tech_tags, executive_impact, key_developments,
                    arc_id, arc_timeline, metrics, key_quotes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                sid, title, summary, link, source, category,
                score, image_url, image_path, now_iso,
                tier, cluster_id, why_it_matters, raw_json,
                primary_entity, event_type, urgency,
                key_people_json, tech_tags_json, exec_impact_json, key_devs_json,
                arc_id, arc_timeline_json,
                metrics_json, quotes_json
            ))
            inserted_count += 1

    conn.commit()
    conn.close()
    invalidate_vault_stats_cache()

    # Compute/store ONNX embeddings outside the stories write transaction so concurrent writers never stall
    try:
        from semantic_engine import store_story_embeddings
        with db_connection() as emb_conn:
            store_story_embeddings(stories, emb_conn)
            emb_conn.commit()
    except Exception:
        pass

    return {
        "inserted": inserted_count,
        "updated": updated_count,
        "total": len(stories)
    }


def get_stories_by_tier(tier: str = "TOP_10", hours: int = 24, limit: int = 10) -> List[Dict[str, Any]]:
    init_vault()
    with db_connection() as conn:
        cursor = conn.cursor()
        cutoff = (datetime.now() - timedelta(hours=hours)).isoformat()

        cursor.execute("""
            SELECT * FROM stories
            WHERE tier = ? AND harvested_at >= ?
            ORDER BY virality_score DESC
            LIMIT ?
        """, (tier, cutoff, limit))

        rows = [dict(r) for r in cursor.fetchall()]
    return _dedupe_story_rows(rows)[:limit]


def get_categorized_digest(hours: int = 24, per_category_limit: int = 5) -> Dict[str, List[Dict[str, Any]]]:
    """Fetches high-scoring stories grouped by category for the daily newsletter."""
    init_vault()
    conn = get_db_connection()
    cursor = conn.cursor()
    cutoff = (datetime.now() - timedelta(hours=hours)).isoformat()

    cursor.execute("""
        SELECT DISTINCT category FROM stories
        WHERE harvested_at >= ?
        ORDER BY category ASC
    """, (cutoff,))
    categories = [r["category"] for r in cursor.fetchall()]

    digest = {}
    for cat in categories:
        cursor.execute("""
            SELECT * FROM stories
            WHERE category = ? AND harvested_at >= ?
            ORDER BY virality_score DESC
            LIMIT ?
        """, (cat, cutoff, per_category_limit))
        digest[cat] = [dict(r) for r in cursor.fetchall()]

    conn.close()
    return digest


def get_vault_stats() -> Dict[str, Any]:
    """Returns real-time analytics on the accumulated intelligence vault (30s TTL cache)."""
    now_ts = time.time()
    if (
        _VAULT_STATS_CACHE["data"] is not None
        and _VAULT_STATS_CACHE["db_path"] == DB_PATH
        and (now_ts - _VAULT_STATS_CACHE["ts"]) < 30.0
    ):
        return _VAULT_STATS_CACHE["data"]

    init_vault()
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) AS total FROM stories")
    total_stories = cursor.fetchone()["total"]

    cursor.execute("SELECT category, COUNT(*) as count FROM stories GROUP BY category ORDER BY count DESC")
    by_category = {r["category"]: r["count"] for r in cursor.fetchall()}

    cursor.execute("SELECT source, COUNT(*) as count FROM stories GROUP BY source ORDER BY count DESC LIMIT 8")
    top_sources = {r["source"]: r["count"] for r in cursor.fetchall()}

    conn.close()
    res = {
        "total_stories": total_stories,
        "by_category": by_category,
        "top_sources": top_sources,
        "db_location": DB_PATH
    }
    _VAULT_STATS_CACHE["ts"] = time.time()
    _VAULT_STATS_CACHE["db_path"] = DB_PATH
    _VAULT_STATS_CACHE["data"] = res
    return res


def save_story_arc(arc_data: Dict[str, Any]) -> None:
    """Persists or updates a multi-day chronological story arc."""
    init_vault()
    conn = get_db_connection()
    cursor = conn.cursor()

    arc_id = arc_data["arc_id"]
    title = arc_data.get("arc_title", "Developing Story Arc")
    entity = arc_data.get("primary_entity", "Ecosystem")
    event_type = arc_data.get("event_type", "INDUSTRY_ANALYSIS")
    first_seen = arc_data.get("first_seen", datetime.now().isoformat())
    last_updated = arc_data.get("last_updated", datetime.now().isoformat())
    chapter_count = int(arc_data.get("chapter_count", 1))
    summary_arc = arc_data.get("summary_arc", "")
    timeline_json = json.dumps(arc_data.get("timeline", []), ensure_ascii=False)

    cursor.execute("""
        INSERT INTO story_arcs (
            arc_id, arc_title, primary_entity, event_type,
            first_seen, last_updated, chapter_count, summary_arc, timeline_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(arc_id) DO UPDATE SET
            arc_title = excluded.arc_title,
            last_updated = excluded.last_updated,
            chapter_count = excluded.chapter_count,
            summary_arc = excluded.summary_arc,
            timeline_json = excluded.timeline_json
    """, (
        arc_id, title, entity, event_type,
        first_seen, last_updated, chapter_count, summary_arc, timeline_json
    ))

    conn.commit()
    conn.close()


def get_story_arc(arc_id: str) -> Optional[Dict[str, Any]]:
    """Retrieves a story arc and its chronological timeline."""
    init_vault()
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM story_arcs WHERE arc_id = ?", (arc_id,))
    row = cursor.fetchone()
    conn.close()

    if not row:
        return None

    arc = dict(row)
    if arc.get("arc_title") and arc.get("chapter_count"):
        arc["arc_title"] = re.sub(r"\(\d+\s+Chapters?\)", f"({int(arc['chapter_count'])} Chapters)", arc["arc_title"])
    if arc.get("timeline_json"):
        arc["timeline"] = json.loads(arc["timeline_json"])
    return arc


def list_recent_arcs(limit: int = 10) -> List[Dict[str, Any]]:
    """Returns the most active developing story arcs."""
    init_vault()
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT * FROM story_arcs
        ORDER BY last_updated DESC, chapter_count DESC
        LIMIT ?
    """, (limit,))
    rows = cursor.fetchall()
    conn.close()

    arcs = []
    for r in rows:
        d = dict(r)
        if d.get("arc_title") and d.get("chapter_count"):
            d["arc_title"] = re.sub(r"\(\d+\s+Chapters?\)", f"({int(d['chapter_count'])} Chapters)", d["arc_title"])
        if d.get("timeline_json"):
            d["timeline"] = json.loads(d["timeline_json"])
        arcs.append(d)
    return arcs


def find_candidate_historical_stories(entity: str, hours_back: int = 168, limit: int = 50) -> List[Dict[str, Any]]:
    """Finds prior stories for the same entity to detect ongoing developing sagas."""
    if not entity or entity in ("Technology Ecosystem", "Ecosystem"):
        return []

    init_vault()
    with db_connection() as conn:
        cursor = conn.cursor()
        cutoff = (datetime.now() - timedelta(hours=hours_back)).isoformat()

        cursor.execute("""
            SELECT id, title, summary, link, source, category, virality_score,
                   harvested_at, primary_entity, event_type, key_people, arc_id
            FROM stories
            WHERE primary_entity = ? AND harvested_at >= ?
            ORDER BY harvested_at ASC
            LIMIT ?
        """, (entity, cutoff, limit))

        rows = [dict(r) for r in cursor.fetchall()]

    return _dedupe_story_rows(rows)[:limit]


def save_subscriber(
    email: str,
    tier: str = "FREE",
    cadence: str = "daily",
    topics: Optional[List[str]] = None
) -> bool:
    """Saves a new newsletter subscriber with cadence and vertical preferences."""
    if not email or "@" not in email:
        return False
    init_vault()
    conn = get_db_connection()
    cursor = conn.cursor()
    now_iso = datetime.now().isoformat()
    clean_cadence = cadence.strip().lower() if cadence in ("daily", "weekly") else "daily"
    topics_json = json.dumps(topics or ["ALL"])
    try:
        cursor.execute("""
            INSERT INTO subscribers (email, subscribed_at, status, tier, cadence, topics_json)
            VALUES (?, ?, 'ACTIVE', ?, ?, ?)
            ON CONFLICT(email) DO UPDATE SET
                status = 'ACTIVE',
                cadence = excluded.cadence,
                topics_json = excluded.topics_json
        """, (email.strip().lower(), now_iso, tier, clean_cadence, topics_json))
        conn.commit()
        return True
    except Exception:
        return False
    finally:
        conn.close()


def acquire_process_lock(name: str, lock_dir: Optional[str] = None, nonblocking: bool = True):
    """Acquires an exclusive advisory flock handle for single-leader workers; returns handle or None."""
    target_dir = lock_dir or DATA_DIR
    os.makedirs(target_dir, exist_ok=True)
    safe_name = re.sub(r"[^a-zA-Z0-9_.-]+", "_", name or "worker")
    lock_path = os.path.join(target_dir, f".{safe_name}.lock")
    fh = open(lock_path, "a+", encoding="utf-8")
    flags = fcntl.LOCK_EX | (fcntl.LOCK_NB if nonblocking else 0)
    try:
        fcntl.flock(fh.fileno(), flags)
        fh.seek(0)
        fh.truncate()
        fh.write(f"{os.getpid()}\n")
        fh.flush()
        return fh
    except OSError:
        try:
            fh.close()
        except Exception:
            pass
        return None


def release_process_lock(fh) -> None:
    """Releases an advisory flock handle obtained via acquire_process_lock."""
    if fh is None:
        return
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass
    try:
        fh.close()
    except Exception:
        pass


def atomic_write_json(path: str, data: Any, *, chmod_mode: Optional[int] = None) -> None:
    """Atomically writes JSON using a temporary file in the destination directory + os.replace."""
    dest_dir = os.path.dirname(path) or DATA_DIR
    os.makedirs(dest_dir, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=f".{os.path.basename(path)}.tmp_", dir=dest_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        os.replace(tmp_path, path)
        if chmod_mode is not None:
            try:
                os.chmod(path, chmod_mode)
            except OSError:
                pass
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def get_subscribers_count() -> int:
    """Returns total active subscriber count."""
    init_vault()
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM subscribers WHERE status = 'ACTIVE'")
    cnt = cursor.fetchone()[0]
    conn.close()
    return cnt


if __name__ == "__main__":
    init_vault()
    stats = get_vault_stats()
    print("Vault Initialized successfully!")
    print(json.dumps(stats, indent=2))
