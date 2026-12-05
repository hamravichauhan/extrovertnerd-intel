"""
ExtrovertNerd Pre-Viral Alpha & Investor Unit-Economics Telemetry
Tracks:
1. Pre-Viral Signal Alpha: timestamps when velocity.py flags an accelerating topic vs. mainstream confirmation.
2. Investor SaaS Metrics: active Pro subscribers, estimated MRR ($29/mo), Free-to-Pro conversion %, and churn %.
STRICT DESIGN: Zero emojis, 100% ExtrovertNerd branded.
"""

from datetime import datetime, timezone
from typing import Dict, Any, Optional
from vault import get_db_connection


def init_alpha_tables():
    """Initializes pre_viral_signals table in tech_vault.db."""
    conn = get_db_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS pre_viral_signals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            keyword TEXT NOT NULL,
            velocity_ratio REAL DEFAULT 1.0,
            flagged_at TEXT NOT NULL,
            mainstream_confirmed INTEGER DEFAULT 0,
            confirmed_at TEXT,
            lead_time_hours REAL
        );
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS story_lead_times (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            early_story_id TEXT NOT NULL,
            early_title TEXT NOT NULL,
            early_source TEXT NOT NULL,
            early_seen_at TEXT NOT NULL,
            mainstream_story_id TEXT NOT NULL,
            mainstream_title TEXT NOT NULL,
            mainstream_source TEXT NOT NULL,
            mainstream_seen_at TEXT NOT NULL,
            sector TEXT DEFAULT 'TECH',
            similarity REAL DEFAULT 0.0,
            lead_time_hours REAL NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(early_story_id, mainstream_story_id)
        );
    """)
    conn.commit()
    conn.close()


def record_pre_viral_signal(keyword: str, velocity_ratio: float) -> int:
    """Logs a pre-viral topic surge for historical alpha verification."""
    init_alpha_tables()
    clean_kw = keyword.strip().lower()
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = get_db_connection()
    cur = conn.execute("""
        INSERT INTO pre_viral_signals (keyword, velocity_ratio, flagged_at)
        VALUES (?, ?, ?)
    """, (clean_kw, float(velocity_ratio), now_iso))
    sig_id = cur.lastrowid
    conn.commit()
    conn.close()
    return int(sig_id)


def confirm_mainstream_pickup(keyword: str, lead_time_hours: Optional[float] = None) -> bool:
    """Marks the latest unconfirmed pre-viral signal for a keyword as confirmed by mainstream media."""
    init_alpha_tables()
    clean_kw = keyword.strip().lower()
    now_dt = datetime.now(timezone.utc)
    conn = get_db_connection()
    row = conn.execute("""
        SELECT id, flagged_at FROM pre_viral_signals
        WHERE keyword = ? AND mainstream_confirmed = 0
        ORDER BY id DESC LIMIT 1
    """, (clean_kw,)).fetchone()

    if not row:
        conn.close()
        return False

    sig_id, flagged_at = row[0], row[1]
    computed_lead = lead_time_hours
    if computed_lead is None:
        try:
            flagged_dt = datetime.fromisoformat(flagged_at.replace("Z", "+00:00"))
            computed_lead = round(max(0.0, (now_dt - flagged_dt).total_seconds() / 3600.0), 2)
        except Exception:
            computed_lead = 0.0

    conn.execute("""
        UPDATE pre_viral_signals
        SET mainstream_confirmed = 1, confirmed_at = ?, lead_time_hours = ?
        WHERE id = ?
    """, (now_dt.isoformat(), float(computed_lead), sig_id))
    conn.commit()
    conn.close()
    return True


def get_investor_metrics() -> Dict[str, Any]:
    """Computes blended SaaS unit economics and pre-viral alpha metrics."""
    init_alpha_tables()
    conn = get_db_connection()

    total_users = conn.execute("SELECT COUNT(*) FROM user_subscriptions").fetchone()[0]
    pro_active = conn.execute(
        "SELECT COUNT(*) FROM user_subscriptions WHERE tier IN ('pro', 'vip', 'enterprise') AND status = 'active'"
    ).fetchone()[0]
    cancelled_users = conn.execute(
        "SELECT COUNT(*) FROM user_subscriptions WHERE status = 'cancelled'"
    ).fetchone()[0]

    total_signals = conn.execute("SELECT COUNT(*) FROM pre_viral_signals").fetchone()[0]
    confirmed_signals = conn.execute(
        "SELECT COUNT(*) FROM pre_viral_signals WHERE mainstream_confirmed = 1"
    ).fetchone()[0]
    avg_lead = conn.execute(
        "SELECT AVG(lead_time_hours) FROM pre_viral_signals WHERE mainstream_confirmed = 1"
    ).fetchone()[0]

    attribution: Dict[str, int] = {}
    try:
        attr_rows = conn.execute("""
            SELECT COALESCE(NULLIF(acquisition_source, ''), 'direct') AS src, COUNT(*)
            FROM user_subscriptions
            WHERE tier IN ('pro', 'vip', 'enterprise') AND status = 'active'
            GROUP BY src
        """).fetchall()
        attribution = {str(r[0]): int(r[1]) for r in attr_rows}
    except Exception:
        attribution = {}
    conn.close()

    mrr_usd = round(pro_active * 29.0, 2)
    conversion_pct = round((pro_active / total_users) * 100.0, 2) if total_users > 0 else 0.0
    churn_denom = pro_active + cancelled_users
    churn_pct = round((cancelled_users / churn_denom) * 100.0, 2) if churn_denom > 0 else 0.0
    alpha_accuracy_pct = round((confirmed_signals / total_signals) * 100.0, 2) if total_signals > 0 else 0.0

    return {
        "mrr_usd": mrr_usd,
        "arr_run_rate_usd": round(mrr_usd * 12.0, 2),
        "total_users": total_users,
        "pro_active": pro_active,
        "cancelled_users": cancelled_users,
        "conversion_pct": conversion_pct,
        "churn_pct": churn_pct,
        "attribution_breakdown": attribution,
        "pre_viral_alpha": {
            "total_flagged": total_signals,
            "mainstream_confirmed": confirmed_signals,
            "accuracy_pct": alpha_accuracy_pct,
            "avg_lead_time_hours": round(float(avg_lead), 2) if avg_lead is not None else 0.0
        }
    }


_LEAD_TIME_CACHE: Dict[str, Any] = {"ts": 0.0, "days": None, "data": None}


EARLY_SOURCE_HINTS = (
    "hacker news", "arxiv", "hugging face", "github", "cisa", "lobste.rs", "dev.to", "nasa", "noaa"
)
MAINSTREAM_SOURCE_HINTS = (
    "techcrunch", "the verge", "verge", "wired", "ars technica", "arstechnica",
    "reuters", "bloomberg", "cnbc", "financial times", "engadget", "venturebeat",
    "the register", "the next web", "mashable", "tom's hardware", "electrek",
    "spacenews", "bleepingcomputer", "dark reading", "krebs", "inc42",
    "tech in asia", "technode", "tech.eu", "yourstory", "e27", "rest of world",
    "coindesk", "cointelegraph", "decrypt", "polygon", "pc gamer", "ign",
    "gamespot", "9to5mac", "9to5google", "marktechpost", "mit news"
)


def _is_early_source(story_id: str, source: str) -> bool:
    sid = (story_id or "").lower()
    src = (source or "").lower()
    return sid.startswith(("hn_", "arxiv_", "hf_", "gh_", "cisa_")) or any(h in src for h in EARLY_SOURCE_HINTS)


def _is_mainstream_source(source: str) -> bool:
    src = (source or "").lower()
    return any(h in src for h in MAINSTREAM_SOURCE_HINTS)


def _parse_iso_utc(ts: str) -> Optional[datetime]:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def track_story_lead_times(stories: Optional[list] = None, lookback_hours: int = 360) -> Dict[str, Any]:
    """
    Matches mainstream media stories against earlier primary/early-wire stories
    (using fastembed vectors when available + lexical Jaccard fallback) and records
    exact lead-time differences in story_lead_times.
    """
    init_alpha_tables()
    from datetime import timedelta
    from intelligence import get_token_set, calculate_jaccard_similarity
    from ripple_engine import classify_sector_key, sector_label_for_key

    conn = get_db_connection()
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=lookback_hours)).isoformat()
    rows = conn.execute(
        """
        SELECT id, title, source, category, primary_entity, harvested_at, summary
        FROM stories
        WHERE harvested_at >= ?
        ORDER BY harvested_at ASC
        LIMIT 2500
        """,
        (cutoff,),
    ).fetchall()

    emb_map = {}
    try:
        from semantic_engine import unpack_embedding
        for er in conn.execute("SELECT story_id, embedding FROM story_embeddings").fetchall():
            vec = unpack_embedding(er[1])
            if vec is not None:
                emb_map[str(er[0])] = vec
    except Exception:
        emb_map = {}

    early_list = []
    mainstream_list = []
    for r in rows:
        item = dict(r)
        sid = str(item.get("id") or "")
        src = str(item.get("source") or "")
        dt = _parse_iso_utc(item.get("harvested_at") or "")
        if not dt or not item.get("title"):
            continue
        item["_dt"] = dt
        item["_tokens"] = get_token_set(item["title"])
        item["_vec"] = emb_map.get(sid)
        if _is_early_source(sid, src):
            early_list.append(item)
        elif _is_mainstream_source(src):
            mainstream_list.append(item)

    if not early_list or not mainstream_list:
        conn.close()
        return {"new_matches": 0, "early_pool": len(early_list), "mainstream_pool": len(mainstream_list)}

    import numpy as np
    now_iso = datetime.now(timezone.utc).isoformat()
    new_matches = 0

    for ms in mainstream_list:
        best_early = None
        best_sim = 0.0
        best_lead = 0.0

        for es in early_list:
            if es["id"] == ms["id"]:
                continue
            lead_h = (ms["_dt"] - es["_dt"]).total_seconds() / 3600.0
            if lead_h < 0.25 or lead_h > 168.0:
                continue

            sim = 0.0
            if es["_vec"] is not None and ms["_vec"] is not None:
                sim = float(np.dot(es["_vec"], ms["_vec"]))
            jacc = calculate_jaccard_similarity(es["_tokens"], ms["_tokens"])
            shared_toks = len(es["_tokens"].intersection(ms["_tokens"]))

            ent_e = str(es.get("primary_entity") or "").strip().lower()
            ent_m = str(ms.get("primary_entity") or "").strip().lower()
            same_ent = bool(ent_e and ent_e == ent_m and ent_e not in ("technology ecosystem", "general", "unknown"))

            matched = (
                sim >= 0.72
                or (same_ent and sim >= 0.62)
                or (shared_toks >= 3 and jacc >= 0.32)
                or (same_ent and shared_toks >= 2 and jacc >= 0.22)
            )
            score = max(sim, jacc)
            if matched and score > best_sim:
                best_sim = score
                best_early = es
                best_lead = round(lead_h, 2)

        if best_early is not None:
            sec_label = sector_label_for_key(classify_sector_key(best_early))
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO story_lead_times (
                    early_story_id, early_title, early_source, early_seen_at,
                    mainstream_story_id, mainstream_title, mainstream_source, mainstream_seen_at,
                    sector, similarity, lead_time_hours, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    best_early["id"],
                    best_early["title"],
                    best_early["source"],
                    best_early["harvested_at"],
                    ms["id"],
                    ms["title"],
                    ms["source"],
                    ms["harvested_at"],
                    sec_label,
                    round(best_sim, 3),
                    best_lead,
                    now_iso,
                ),
            )
            if cur.rowcount and cur.rowcount > 0:
                new_matches += 1

    conn.commit()
    conn.close()
    return {
        "new_matches": new_matches,
        "early_pool": len(early_list),
        "mainstream_pool": len(mainstream_list),
    }


def get_story_lead_badge(story_id: str) -> Optional[str]:
    """Returns a concise early-detection badge if ExtrovertNerd beat mainstream media on this story."""
    if not story_id:
        return None
    try:
        init_alpha_tables()
        conn = get_db_connection()
        row = conn.execute(
            """
            SELECT mainstream_source, lead_time_hours
            FROM story_lead_times
            WHERE early_story_id = ?
            ORDER BY lead_time_hours DESC
            LIMIT 1
            """,
            (story_id,),
        ).fetchone()
        conn.close()
        if row:
            outlet = str(row[0]).split(",")[0].strip()
            return f"SPOTTED +{float(row[1]):.1f}H BEFORE {outlet.upper()}"
    except Exception:
        pass
    return None


def get_lead_time_analytics(days: int = 30) -> Dict[str, Any]:
    """Returns lead-time comparisons, outlet/sector breakdowns, and unpicked early alpha (300s TTL cache)."""
    import time as _t
    global _LEAD_TIME_CACHE
    now_ts = _t.time()
    if _LEAD_TIME_CACHE["data"] is not None and _LEAD_TIME_CACHE["days"] == days and (now_ts - _LEAD_TIME_CACHE["ts"]) < 300:
        return _LEAD_TIME_CACHE["data"]
    init_alpha_tables()
    from datetime import timedelta

    conn = get_db_connection()
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    matches = [
        dict(r)
        for r in conn.execute(
            """
            SELECT * FROM story_lead_times
            WHERE mainstream_seen_at >= ?
            ORDER BY mainstream_seen_at DESC, lead_time_hours DESC
            LIMIT 200
            """,
            (cutoff,),
        ).fetchall()
    ]

    # Unpicked high-signal early stories from last 48h
    cutoff_48h = (datetime.now(timezone.utc) - timedelta(hours=48)).isoformat()
    early_recent = [
        dict(r)
        for r in conn.execute(
            """
            SELECT s.id, s.title, s.source, s.category, s.virality_score, s.harvested_at, s.link
            FROM stories s
            LEFT JOIN story_lead_times lt ON lt.early_story_id = s.id
            WHERE lt.id IS NULL
              AND s.harvested_at >= ?
              AND s.virality_score >= 65
            ORDER BY s.virality_score DESC, s.harvested_at DESC
            LIMIT 60
            """,
            (cutoff_48h,),
        ).fetchall()
    ]
    conn.close()

    unpicked_alpha = [
        r for r in early_recent if _is_early_source(str(r.get("id") or ""), str(r.get("source") or ""))
    ][:10]

    if not matches:
        return {
            "summary": {
                "total_matches": 0,
                "avg_lead_hours": 0.0,
                "max_lead_hours": 0.0,
                "fastest_early_wire": "—",
                "top_pickup_sector": "—",
            },
            "recent_matches": [],
            "by_early_source": [],
            "by_mainstream_outlet": [],
            "by_sector": [],
            "unpicked_alpha": unpicked_alpha,
        }

    total = len(matches)
    avg_lead = round(sum(float(m["lead_time_hours"]) for m in matches) / total, 2)
    max_lead = round(max(float(m["lead_time_hours"]) for m in matches), 2)

    early_agg: Dict[str, list] = {}
    ms_agg: Dict[str, list] = {}
    sec_agg: Dict[str, list] = {}
    for m in matches:
        esrc = str(m["early_source"]).split(",")[0].strip()
        msrc = str(m["mainstream_source"]).split(",")[0].strip()
        sec = str(m.get("sector") or "Tech").strip()
        lh = float(m["lead_time_hours"])
        early_agg.setdefault(esrc, []).append(lh)
        ms_agg.setdefault(msrc, []).append(lh)
        sec_agg.setdefault(sec, []).append(lh)

    by_early = sorted(
        [
            {"source": k, "matches": len(v), "avg_lead_hours": round(sum(v) / len(v), 2)}
            for k, v in early_agg.items()
        ],
        key=lambda x: (x["matches"], x["avg_lead_hours"]),
        reverse=True,
    )
    by_ms = sorted(
        [
            {"outlet": k, "pickups": len(v), "avg_delay_hours": round(sum(v) / len(v), 2)}
            for k, v in ms_agg.items()
        ],
        key=lambda x: x["pickups"],
        reverse=True,
    )
    by_sec = sorted(
        [
            {"sector": k, "count": len(v), "pct": round((len(v) / total) * 100), "avg_lead_hours": round(sum(v) / len(v), 2)}
            for k, v in sec_agg.items()
        ],
        key=lambda x: x["count"],
        reverse=True,
    )

    res = {
        "summary": {
            "total_matches": total,
            "avg_lead_hours": avg_lead,
            "max_lead_hours": max_lead,
            "fastest_early_wire": by_early[0]["source"] if by_early else "—",
            "top_pickup_sector": by_sec[0]["sector"] if by_sec else "—",
        },
        "recent_matches": matches[:20],
        "by_early_source": by_early[:12],
        "by_mainstream_outlet": by_ms[:25],
        "by_sector": by_sec,
        "unpicked_alpha": unpicked_alpha,
    }
    _LEAD_TIME_CACHE["ts"] = _t.time()
    _LEAD_TIME_CACHE["days"] = days
    _LEAD_TIME_CACHE["data"] = res
    return res
