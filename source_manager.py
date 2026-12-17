"""
ExtrovertNerd Adaptive Source Intelligence & Scheduling Engine
Learns each source's peak UTC publishing windows, tracks first-mover wins and
signal-to-noise ratios, auto-promotes/pauses sources, and discovers new high-signal
domains from Hacker News and Reddit outbound links.
"""

import json
import re
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional
from urllib.parse import urlparse

import requests

from vault import get_db_connection

IGNORED_DISCOVERY_DOMAINS = {
    "news.ycombinator.com",
    "reddit.com",
    "www.reddit.com",
    "github.com",
    "youtube.com",
    "www.youtube.com",
    "youtu.be",
    "twitter.com",
    "x.com",
    "en.wikipedia.org",
    "arxiv.org",
    "huggingface.co",
    "techcrunch.com",
    "theverge.com",
    "www.theverge.com",
    "wired.com",
    "www.wired.com",
    "arstechnica.com",
}


def init_source_tables() -> None:
    conn = get_db_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS source_metrics (
            source_name TEXT PRIMARY KEY,
            feed_url TEXT DEFAULT '',
            kept_count INTEGER DEFAULT 0,
            noise_dropped INTEGER DEFAULT 0,
            duplicate_count INTEGER DEFAULT 0,
            first_mover_wins INTEGER DEFAULT 0,
            avg_conviction REAL DEFAULT 0.0,
            hour_histogram TEXT DEFAULT '{}',
            peak_hours_utc TEXT DEFAULT '[]',
            source_score REAL DEFAULT 50.0,
            tier TEXT DEFAULT 'active',
            recommended_interval_min INTEGER DEFAULT 60,
            last_polled_at TEXT,
            updated_at TEXT
        );
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS candidate_sources (
            domain TEXT PRIMARY KEY,
            sample_url TEXT,
            feed_url TEXT DEFAULT '',
            mention_count INTEGER DEFAULT 1,
            avg_score REAL DEFAULT 0.0,
            status TEXT DEFAULT 'discovered',
            first_seen_at TEXT,
            last_seen_at TEXT
        );
    """)
    conn.commit()
    conn.close()


def _parse_utc_hour(ts_val: Any) -> int:
    if isinstance(ts_val, (int, float)) and ts_val > 0:
        try:
            return datetime.fromtimestamp(float(ts_val), tz=timezone.utc).hour
        except Exception:
            pass
    if isinstance(ts_val, str) and ts_val.strip():
        try:
            dt = datetime.fromisoformat(ts_val.strip().replace("Z", "+00:00"))
            return dt.astimezone(timezone.utc).hour if dt.tzinfo else dt.hour
        except Exception:
            pass
    return datetime.now(timezone.utc).hour


def _compute_source_score(
    kept: int,
    noise: int,
    dupes: int,
    first_wins: int,
    avg_conv: float,
) -> float:
    total_seen = max(1, kept + noise + dupes)
    snr = kept / total_seen  # 0.0 - 1.0
    first_rate = min(1.0, first_wins / max(1, kept)) if kept > 0 else 0.0
    quality = min(1.0, max(0.0, avg_conv / 100.0))
    score = (0.40 * first_rate + 0.30 * quality + 0.25 * snr + 0.05) * 100.0
    return round(min(100.0, max(0.0, score)), 1)


def _compute_tier_and_interval(score: float, total_seen: int, peak_hours: List[int], now_hour: int) -> tuple:
    if total_seen >= 15 and score < 25.0:
        return "paused", 0
    is_peak = (now_hour in peak_hours) if peak_hours else True
    if score >= 62.0:
        return "tier_1", (10 if is_peak else 45)
    return "active", (30 if is_peak else 120)


def record_source_batch(
    kept_items: List[Dict[str, Any]],
    noise_items: Optional[List[Dict[str, Any]]] = None,
    duplicate_items: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Updates per-source publish-hour histograms, SNR, and adaptive polling intervals."""
    init_source_tables()
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    now_hour = now.hour

    grouped: Dict[str, Dict[str, Any]] = {}

    def _ensure(src: str) -> Dict[str, Any]:
        if src not in grouped:
            grouped[src] = {"kept": 0, "noise": 0, "dupes": 0, "scores": [], "hours": []}
        return grouped[src]

    for it in kept_items:
        src = str(it.get("source") or "Verified").strip()
        g = _ensure(src)
        g["kept"] += 1
        g["scores"].append(float(it.get("virality_score", it.get("score", 55)) or 55))
        g["hours"].append(_parse_utc_hour(it.get("published_at") or it.get("harvested_at")))

    for it in (noise_items or []):
        src = str(it.get("source") or "Verified").strip()
        _ensure(src)["noise"] += 1

    for it in (duplicate_items or []):
        src = str(it.get("source") or "Verified").strip()
        _ensure(src)["dupes"] += 1

    conn = get_db_connection()
    cur = conn.cursor()
    updated = 0

    for src, g in grouped.items():
        row = cur.execute("SELECT * FROM source_metrics WHERE source_name = ?", (src,)).fetchone()
        if row:
            prev_kept = int(row["kept_count"] or 0)
            prev_noise = int(row["noise_dropped"] or 0)
            prev_dupes = int(row["duplicate_count"] or 0)
            prev_wins = int(row["first_mover_wins"] or 0)
            prev_avg = float(row["avg_conviction"] or 0.0)
            try:
                hist = json.loads(row["hour_histogram"] or "{}")
            except Exception:
                hist = {}
        else:
            prev_kept = prev_noise = prev_dupes = prev_wins = 0
            prev_avg = 0.0
            hist = {}

        for h in g["hours"]:
            hk = str(h)
            hist[hk] = int(hist.get(hk, 0)) + 1

        new_kept = prev_kept + g["kept"]
        new_noise = prev_noise + g["noise"]
        new_dupes = prev_dupes + g["dupes"]
        batch_avg = sum(g["scores"]) / len(g["scores"]) if g["scores"] else prev_avg
        new_avg = round(((prev_avg * prev_kept) + (batch_avg * g["kept"])) / max(1, new_kept), 1) if g["kept"] else prev_avg

        # Top 4 UTC hours by publication count
        sorted_hours = sorted(hist.items(), key=lambda kv: kv[1], reverse=True)
        peak_hours = sorted([int(k) for k, _ in sorted_hours[:4]])

        # Credit first-mover automatically for early primary research/dev wires
        wins = prev_wins
        if any(k in src.lower() for k in ("arxiv", "hugging face", "hacker news")):
            wins += g["kept"]

        score = _compute_source_score(new_kept, new_noise, new_dupes, wins, new_avg)
        tier, interval = _compute_tier_and_interval(score, new_kept + new_noise + new_dupes, peak_hours, now_hour)

        cur.execute("""
            INSERT INTO source_metrics (
                source_name, kept_count, noise_dropped, duplicate_count, first_mover_wins,
                avg_conviction, hour_histogram, peak_hours_utc, source_score, tier,
                recommended_interval_min, last_polled_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(source_name) DO UPDATE SET
                kept_count = excluded.kept_count,
                noise_dropped = excluded.noise_dropped,
                duplicate_count = excluded.duplicate_count,
                first_mover_wins = excluded.first_mover_wins,
                avg_conviction = excluded.avg_conviction,
                hour_histogram = excluded.hour_histogram,
                peak_hours_utc = excluded.peak_hours_utc,
                source_score = excluded.source_score,
                tier = excluded.tier,
                recommended_interval_min = excluded.recommended_interval_min,
                last_polled_at = excluded.last_polled_at,
                updated_at = excluded.updated_at
        """, (
            src, new_kept, new_noise, new_dupes, wins,
            new_avg, json.dumps(hist), json.dumps(peak_hours),
            score, tier, interval, now_iso, now_iso,
        ))
        updated += 1

    conn.commit()
    conn.close()
    return {"sources_updated": updated}


def discover_candidate_domains(items: List[Dict[str, Any]]) -> List[str]:
    """Mines outbound domains from HN/Reddit posts to discover new primary tech sources."""
    init_source_tables()
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = get_db_connection()
    cur = conn.cursor()
    promoted_candidates: List[str] = []

    for it in items:
        src = str(it.get("source") or "").lower()
        if "hacker news" not in src and "reddit" not in src:
            continue
        link = str(it.get("link") or "").strip()
        if not link.startswith(("http://", "https://")):
            continue
        domain = urlparse(link).netloc.lower()
        if not domain or domain in IGNORED_DISCOVERY_DOMAINS:
            continue
        score = float(it.get("virality_score", it.get("score", 55)) or 55)
        row = cur.execute("SELECT mention_count, avg_score, status FROM candidate_sources WHERE domain = ?", (domain,)).fetchone()
        if row:
            cnt = int(row["mention_count"] or 0) + 1
            avg_s = round(((float(row["avg_score"] or 0) * (cnt - 1)) + score) / cnt, 1)
            status = row["status"]
            if cnt >= 3 and status == "discovered":
                status = "trial"
                promoted_candidates.append(domain)
            cur.execute(
                "UPDATE candidate_sources SET mention_count = ?, avg_score = ?, status = ?, last_seen_at = ? WHERE domain = ?",
                (cnt, avg_s, status, now_iso, domain),
            )
        else:
            cur.execute(
                "INSERT INTO candidate_sources (domain, sample_url, mention_count, avg_score, status, first_seen_at, last_seen_at) VALUES (?, ?, 1, ?, 'discovered', ?, ?)",
                (domain, link, score, now_iso, now_iso),
            )

    conn.commit()
    conn.close()
    return promoted_candidates


def probe_candidate_feed(domain: str, timeout: int = 4) -> Optional[str]:
    """Probes common RSS/Atom endpoints for a trial candidate domain."""
    clean_dom = re.sub(r"[^a-zA-Z0-9.-]", "", domain.strip().lower()).strip(".")
    if not clean_dom or clean_dom in ("localhost", "169.254.169.254") or clean_dom.endswith((".internal", ".local")):
        return None
    from webhook_engine import safe_http_request
    for path in ("/feed", "/rss.xml", "/feed.xml", "/atom.xml", "/rss"):
        candidate_url = f"https://{clean_dom}{path}"
        try:
            res = safe_http_request(
                requests.get,
                candidate_url,
                max_redirects=2,
                max_bytes=2 * 1024 * 1024,
                timeout=timeout,
                headers={"User-Agent": "ExtrovertNerdBot/1.0"},
            )
            if res.status_code == 200 and any(tok in res.text[:400].lower() for tok in ("<rss", "<feed", "<channel")):
                conn = get_db_connection()
                conn.execute("UPDATE candidate_sources SET feed_url = ? WHERE domain = ?", (candidate_url, clean_dom))
                conn.commit()
                conn.close()
                return candidate_url
        except Exception:
            continue
    return None


def should_poll_source(source_name: str, now_utc: Optional[datetime] = None) -> bool:
    """Adaptive scheduler gate: skips paused sources and respects learned peak polling intervals."""
    init_source_tables()
    now = now_utc or datetime.now(timezone.utc)
    conn = get_db_connection()
    row = conn.execute(
        "SELECT tier, recommended_interval_min, last_polled_at FROM source_metrics WHERE source_name = ?",
        (source_name,),
    ).fetchone()
    conn.close()
    if not row:
        return True
    if row["tier"] == "paused":
        return False
    interval = int(row["recommended_interval_min"] or 60)
    last_raw = row["last_polled_at"]
    if not last_raw:
        return True
    try:
        last_dt = datetime.fromisoformat(str(last_raw).replace("Z", "+00:00"))
        if last_dt.tzinfo is None:
            last_dt = last_dt.replace(tzinfo=timezone.utc)
        elapsed_min = (now - last_dt).total_seconds() / 60.0
        return elapsed_min >= interval
    except Exception:
        return True


def backfill_source_metrics_from_vault() -> Dict[str, Any]:
    """Seeds source_metrics from existing stories in tech_vault.db."""
    init_source_tables()
    conn = get_db_connection()
    rows = [dict(r) for r in conn.execute("SELECT source, virality_score, harvested_at, link FROM stories").fetchall()]
    conn.close()
    res = record_source_batch(rows)
    discover_candidate_domains(rows)
    return res


def get_source_telemetry(limit: int = 18) -> Dict[str, Any]:
    """Returns ranked source performance, learned UTC peak hours, and discovered candidates."""
    init_source_tables()
    conn = get_db_connection()
    s_rows = [dict(r) for r in conn.execute(
        "SELECT * FROM source_metrics ORDER BY source_score DESC, kept_count DESC LIMIT ?",
        (limit,),
    ).fetchall()]
    c_rows = [dict(r) for r in conn.execute(
        "SELECT * FROM candidate_sources ORDER BY mention_count DESC, avg_score DESC LIMIT 12"
    ).fetchall()]
    conn.close()

    for s in s_rows:
        try:
            s["peak_hours_utc"] = json.loads(s.get("peak_hours_utc") or "[]")
        except Exception:
            s["peak_hours_utc"] = []

    tier_1 = sum(1 for s in s_rows if s.get("tier") == "tier_1")
    paused = sum(1 for s in s_rows if s.get("tier") == "paused")
    return {
        "summary": {
            "tracked_sources": len(s_rows),
            "tier_1_fast_poll": tier_1,
            "paused_low_signal": paused,
            "candidate_domains": len(c_rows),
        },
        "sources": s_rows,
        "candidates": c_rows,
    }
