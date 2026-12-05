import re
import time
import sqlite3
from datetime import datetime, timedelta
from typing import List, Dict, Any
from vault import get_db_connection

_VELOCITY_CACHE: Dict[str, Any] = {"ts": 0.0, "key": None, "data": None}

STOPWORDS = {
    "with", "that", "this", "from", "have", "more", "their", "about", "which",
    "after", "into", "over", "these", "could", "would", "first", "than", "been",
    "when", "where", "there", "what", "will", "latest", "just", "being", "warns",
    "using", "month", "next", "shows", "news", "today", "report", "tech", "video",
    "some", "other", "them", "then", "also", "most", "only", "were", "time", "like",
    "such", "many", "make", "made", "much", "very", "your", "even", "back", "well"
}


def extract_keywords(text: str) -> List[str]:
    if not text:
        return []
    words = re.findall(r'\b[a-zA-Z0-9_\-]{4,}\b', text.lower())
    return [w for w in words if w not in STOPWORDS and not w.isdigit()]


def compute_trend_velocity(hours_recent: int = 48, hours_baseline: int = 168) -> List[Dict[str, Any]]:
    """
    Computes keyword velocity acceleration across time windows (180s TTL cache).
    Ratio = (Mentions in recent window) / (Mentions in baseline window)
    """
    cache_key = (hours_recent, hours_baseline)
    now_ts = time.time()
    if _VELOCITY_CACHE["data"] is not None and _VELOCITY_CACHE["key"] == cache_key and (now_ts - _VELOCITY_CACHE["ts"]) < 180:
        return _VELOCITY_CACHE["data"]
    conn = get_db_connection()
    cursor = conn.cursor()

    now = datetime.now()
    cutoff_recent = (now - timedelta(hours=hours_recent)).isoformat()
    cutoff_baseline = (now - timedelta(hours=hours_baseline)).isoformat()

    # 1. Fetch recent stories
    cursor.execute("""
        SELECT id, title, summary, category, virality_score, source
        FROM stories
        WHERE harvested_at >= ?
    """, (cutoff_recent,))
    recent_rows = cursor.fetchall()

    # 2. Fetch baseline stories (prior window)
    cursor.execute("""
        SELECT id, title, summary
        FROM stories
        WHERE harvested_at >= ? AND harvested_at < ?
    """, (cutoff_baseline, cutoff_recent))
    baseline_rows = cursor.fetchall()

    conn.close()

    recent_counts = {}
    recent_categories = {}
    recent_sources = {}
    recent_scores = {}

    for r in recent_rows:
        text = f"{r['title']} {r['summary']}"
        tokens = set(extract_keywords(text))
        for token in tokens:
            recent_counts[token] = recent_counts.get(token, 0) + 1
            recent_categories.setdefault(token, set()).add(r["category"])
            recent_sources.setdefault(token, set()).add(r["source"])
            recent_scores.setdefault(token, []).append(r["virality_score"] or 50)

    baseline_counts = {}
    for r in baseline_rows:
        text = f"{r['title']} {r['summary']}"
        tokens = set(extract_keywords(text))
        for token in tokens:
            baseline_counts[token] = baseline_counts.get(token, 0) + 1

    # 3. Compute acceleration and velocity score
    trends = []
    for token, recent_cnt in recent_counts.items():
        if recent_cnt < 2:  # Filter out one-off mentions
            continue

        base_cnt = baseline_counts.get(token, 0)
        # Normalized velocity ratio
        velocity_ratio = round((recent_cnt * 1.0) / (base_cnt + 1.0), 2)
        avg_score = sum(recent_scores[token]) / len(recent_scores[token])

        # Combined Momentum Index (0 - 100)
        momentum_index = min(100, int((velocity_ratio * 15) + (recent_cnt * 8) + (avg_score * 0.3)))

        # Status badge
        if velocity_ratio >= 3.0:
            status = "[EXPLODING]"
        elif velocity_ratio >= 1.5:
            status = "[SURGING]"
        else:
            status = "[ACTIVE]"

        trends.append({
            "keyword": token.title(),
            "status": status,
            "velocity_ratio": velocity_ratio,
            "recent_mentions": recent_cnt,
            "baseline_mentions": base_cnt,
            "momentum_index": momentum_index,
            "categories": list(recent_categories[token])[:2],
            "sources": list(recent_sources[token])[:3]
        })

    result = sorted(trends, key=lambda x: (x["velocity_ratio"], x["momentum_index"]), reverse=True)
    _VELOCITY_CACHE["ts"] = time.time()
    _VELOCITY_CACHE["key"] = cache_key
    _VELOCITY_CACHE["data"] = result
    return result


def get_pre_viral_alerts(min_velocity: float = 1.5, limit: int = 5) -> List[Dict[str, Any]]:
    """Identifies topics surging on developer/research channels before mainstream peak."""
    all_trends = compute_trend_velocity()
    alerts = []
    for t in all_trends:
        # Check if research or dev sources are driving it
        sources_str = " ".join(t["sources"]).lower()
        is_early_signal = any(s in sources_str for s in ["arxiv", "hugging face", "hacker news", "reddit", "mit"])
        if t["velocity_ratio"] >= min_velocity and (is_early_signal or t["momentum_index"] >= 50):
            alerts.append(t)
        if len(alerts) >= limit:
            break
    return alerts


if __name__ == "__main__":
    print("Testing Trend Velocity Radar...")
    trends = compute_trend_velocity()
    print(f"Total calculated trends: {len(trends)}")
    for t in trends[:5]:
        print(f" - [{t['status']}] {t['keyword']} (Velocity: {t['velocity_ratio']}x, Mentions: {t['recent_mentions']}, Momentum: {t['momentum_index']})")
