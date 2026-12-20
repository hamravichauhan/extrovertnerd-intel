"""
ExtrovertNerd Cross-Sector Ripple & Intelligence Analytics Engine
Powers:
- Phase 1: 4-Tile 'What Changed Today' Daily Diff & Homepage Ripple Pills
- Phase 2: 3-Step Visual Ripple Flow & Early-Signal Lead-Time on /story/{id}
- Phase 3: Live Intelligence Dashboards (/intel: Funding Tracker, CVE Board, 6-Sector Heat Map, Under-Reported Gems)
- Phase 4: Company / Entity Intelligence Pages (/entity/{name})
"""

import re
import json
import html
import time
import threading
from datetime import datetime, timedelta, timezone
from typing import List, Dict, Any, Optional, Tuple
from vault import get_db_connection, _dedupe_story_rows

_INTEL_CACHE: Dict[str, Tuple[float, Any]] = {}
_CACHE_LOCK = threading.Lock()


def invalidate_intel_cache() -> None:
    """Clears cached dashboard/diff payloads after new stories are indexed."""
    with _CACHE_LOCK:
        _INTEL_CACHE.clear()


def _cache_get(key: str, ttl_seconds: int) -> Optional[Any]:
    with _CACHE_LOCK:
        entry = _INTEL_CACHE.get(key)
        if entry and (time.time() - entry[0]) < ttl_seconds:
            return entry[1]
    return None


def _cache_set(key: str, val: Any) -> Any:
    with _CACHE_LOCK:
        _INTEL_CACHE[key] = (time.time(), val)
    return val


# Canonical 6 sectors matching the public platform (ordered specific-first to avoid false AI matches)
CORE_SECTORS: List[Tuple[str, str, List[str]]] = [
    ("security", "Cybersecurity", ["security", "cybersecurity", "cve", "cyber", "hack", "zero-day", "malware", "cisa", "breach", "ransomware"]),
    ("space", "Space & DeepTech", ["space", "spacex", "quantum", "orbit", "orbital", "nasa", "satellite", "physics", "robotics"]),
    ("hardware", "Silicon & EVs", ["chip", "chips", "nvidia", "semiconductor", "gpu", "hardware", "ev", "erev", "battery", "tesla", "electrek", "catl"]),
    ("cloud", "Dev & Cloud", ["dev", "cloud", "github", "kubernetes", "linux", "rust", "api", "infra", "open source", "docker"]),
    ("business", "Startups & VC", ["startup", "raises", "funding", "series", "venture", "valuation", "acquisition", "ipo", "seed"]),
    ("ai", "AI & Models", ["ai", "llm", "llms", "model", "openai", "anthropic", "deepmind", "neural", "agent", "gemini", "claude", "deepseek"]),
]

# Cross-sector causal dependency graph: trigger_sector -> [(target_sector_key, target_label, impact_template)]
RIPPLE_RULES: Dict[str, List[Tuple[str, str, str]]] = {
    "ai": [
        ("hardware", "Silicon & EVs", "Drives GPU/NPU compute demand and datacenter power/cooling upgrades."),
        ("cloud", "Dev & Cloud", "Reshapes inference serving stacks, API pricing, and agent orchestration."),
        ("business", "Startups & VC", "Compresses wrapper moats while accelerating vertical AI funding."),
    ],
    "security": [
        ("cloud", "Dev & Cloud", "Forces immediate patch cycles, WAF rules, and container/CI hardening."),
        ("ai", "AI & Models", "Expands automated vulnerability scanning and defensive AI tooling."),
        ("business", "Startups & VC", "Boosts enterprise security budgets and zero-trust vendor adoption."),
    ],
    "business": [
        ("ai", "AI & Models", "Signals where institutional capital is concentrating across foundation/applied layers."),
        ("cloud", "Dev & Cloud", "Increases downstream cloud compute and infrastructure spend."),
        ("security", "Cybersecurity", "Raises enterprise compliance and security due-diligence requirements."),
    ],
    "cloud": [
        ("ai", "AI & Models", "Lowers serving latency and deployment friction for production AI workloads."),
        ("security", "Cybersecurity", "Introduces new supply-chain and runtime surface area to monitor."),
        ("business", "Startups & VC", "Enables leaner engineering teams to scale faster with lower infra cost."),
    ],
    "space": [
        ("hardware", "Silicon & EVs", "Pushes radiation-hardened silicon, thermal dissipation, and battery density."),
        ("cloud", "Dev & Cloud", "Expands non-terrestrial connectivity, edge routing, and orbital compute."),
        ("business", "Startups & VC", "Unlocks deep-tech defense, launch, and dual-use venture capital."),
    ],
    "hardware": [
        ("ai", "AI & Models", "Directly alters training/inference $/token economics and model scaling ceilings."),
        ("cloud", "Dev & Cloud", "Reshapes hyperscaler capex, cluster networking, and regional capacity."),
        ("space", "Space & DeepTech", "Advances high-density power, robotics, and extreme-environment compute."),
    ],
}


def classify_sector_key(story: Dict[str, Any]) -> str:
    """Classifies a story into one of the 6 core sectors using whole-word matching."""
    blob = f"{story.get('category', '')} {story.get('title', '')}".lower()
    for sec_key, _label, kws in CORE_SECTORS:
        for k in kws:
            if re.search(rf"\b{re.escape(k)}\b", blob):
                return sec_key
    return "ai"


def sector_label_for_key(sec_key: str) -> str:
    for k, label, _ in CORE_SECTORS:
        if k == sec_key:
            return label
    return "Technology"


def _parse_usd_millions(text: str) -> Optional[float]:
    """Extracts the largest $M or $B figure in text as USD millions."""
    matches = re.findall(r"\$(\d+(?:\.\d+)?)\s*(billion|million|bn|m|b)\b", text or "", re.IGNORECASE)
    best = None
    for num_str, unit in matches:
        val = float(num_str)
        u = unit.lower()
        if u in ("b", "bn", "billion"):
            val *= 1000.0
        if val > 500000:  # Ignore unrealistic macro outliers
            continue
        if best is None or val > best:
            best = val
    return best


def _extract_round_and_valuation(title: str, summary: str = "") -> Tuple[Optional[float], Optional[float]]:
    """
    Separates actual Amount Raised from Valuation so '$250M at $7B valuation'
    reports Raised=$250M and Valuation=$7B (instead of $7B raised).
    """
    blob = f"{title} {summary}".strip()
    val_m: Optional[float] = None
    val_match = re.search(r"\$(\d+(?:\.\d+)?)\s*(billion|million|bn|m|b)\s+valuation\b", blob, re.IGNORECASE)
    if val_match:
        val_m = float(val_match.group(1)) * (1000.0 if val_match.group(2).lower() in ("b", "bn", "billion") else 1.0)

    # Prefer amount directly following a funding verb
    raised_m: Optional[float] = None
    raise_match = re.search(
        r"\b(?:raises|raised|secures|secured|closes|closed|leads|led|bags|lands|gets)\s+(?:a\s+)?(?:whopping\s+)?\$(\d+(?:\.\d+)?)\s*(billion|million|bn|m|b)\b",
        blob,
        re.IGNORECASE,
    )
    if raise_match:
        raised_m = float(raise_match.group(1)) * (1000.0 if raise_match.group(2).lower() in ("b", "bn", "billion") else 1.0)
    else:
        # Fallback: remove valuation clause and pick first $M/$B
        cleaned = re.sub(r"\$\d+(?:\.\d+)?\s*(?:billion|million|bn|m|b)\s+valuation\b", "", blob, flags=re.IGNORECASE)
        raised_m = _parse_usd_millions(cleaned)

    return raised_m, val_m


def _format_usd_millions(val_m: float) -> str:
    if val_m >= 1000.0:
        return f"${val_m / 1000.0:.1f}B".replace(".0B", "B")
    return f"${val_m:.0f}M" if val_m >= 10 else f"${val_m:.1f}M"


def compute_story_ripples(story: Dict[str, Any], max_ripples: int = 3) -> Dict[str, Any]:
    """
    Computes cross-sector ripples for a story and pulls matching real stories
    from affected downstream sectors in tech_vault.db.
    """
    src_key = classify_sector_key(story)
    src_label = sector_label_for_key(src_key)
    rules = RIPPLE_RULES.get(src_key, RIPPLE_RULES["ai"])[:max_ripples]

    story_id = str(story.get("id") or "")
    entity = str(story.get("primary_entity") or "").strip()
    title_words = [
        w for w in re.findall(r"[a-z0-9]+", (story.get("title") or "").lower())
        if len(w) >= 4
    ][:6]

    conn = get_db_connection()
    cur = conn.cursor()

    ripples: List[Dict[str, Any]] = []
    for target_key, target_label, impact_text in rules:
        target_kws = next((kws for k, _lbl, kws in CORE_SECTORS if k == target_key), [])
        related_story = None
        if target_kws:
            sec_clause = " OR ".join(["LOWER(category) LIKE ? OR LOWER(title) LIKE ?" for _ in target_kws])
            sec_params = [p for k in target_kws for p in (f"%{k}%", f"%{k}%")]

            # Prefer stories in target sector that share entity or title keyword
            if entity and entity.lower() not in ("technology ecosystem", "general"):
                cur.execute(
                    f"SELECT id, title, source, link, harvested_at FROM stories "
                    f"WHERE id != ? AND ({sec_clause}) AND (LOWER(title) LIKE ? OR LOWER(summary) LIKE ?) "
                    f"ORDER BY harvested_at DESC LIMIT 1",
                    [story_id] + sec_params + [f"%{entity.lower()}%", f"%{entity.lower()}%"],
                )
                row = cur.fetchone()
                if row:
                    related_story = dict(row)

            if not related_story:
                cur.execute(
                    f"SELECT id, title, source, link, harvested_at FROM stories "
                    f"WHERE id != ? AND ({sec_clause}) "
                    f"ORDER BY virality_score DESC, harvested_at DESC LIMIT 1",
                    [story_id] + sec_params,
                )
                row = cur.fetchone()
                if row:
                    related_story = dict(row)

        ripples.append({
            "sector_key": target_key,
            "sector_label": target_label,
            "impact": impact_text,
            "related_story": related_story,
        })

    conn.close()
    return {
        "trigger_sector_key": src_key,
        "trigger_sector_label": src_label,
        "ripple_labels": [r["sector_label"] for r in ripples],
        "ripples": ripples,
    }


def attach_lightweight_ripples(stories: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Fast in-memory ripple tag attachment for homepage cards (zero extra DB queries)."""
    for s in stories:
        src_key = classify_sector_key(s)
        rules = RIPPLE_RULES.get(src_key, RIPPLE_RULES["ai"])[:3]
        s["ripple_labels"] = [r[1] for r in rules]
    return stories


def get_early_signal_lead_time(story: Dict[str, Any]) -> Optional[str]:
    """
    Checks whether a story was spotted early before mainstream press coverage
    or originated on primary research/dev feeds (arXiv, GitHub, HN, Hugging Face).
    """
    try:
        from alpha_tracker import get_story_lead_badge
        badge = get_story_lead_badge(str(story.get("id") or ""))
        if badge:
            return badge
    except Exception:
        pass
    sid = str(story.get("id") or "").lower()
    src = str(story.get("source") or "").lower()
    if sid.startswith(("arxiv_", "hf_", "gh_", "hn_", "cisa_")) or any(
        k in src for k in ("arxiv", "hugging face", "github", "hacker news", "cisa")
    ):
        return "PRIMARY EARLY SIGNAL"

    entity = str(story.get("primary_entity") or "").strip()
    if not entity or entity.lower() in ("technology ecosystem", "general", "unknown") or len(entity) < 3:
        return None

    harvested = str(story.get("harvested_at") or "")
    if not harvested:
        return None

    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT harvested_at, source FROM stories
        WHERE id != ?
          AND (LOWER(title) LIKE ? OR LOWER(primary_entity) LIKE ?)
          AND (id LIKE 'arxiv_%' OR id LIKE 'hf_%' OR id LIKE 'gh_%' OR id LIKE 'hn_%')
          AND harvested_at < ?
        ORDER BY harvested_at ASC LIMIT 1
        """,
        (str(story.get("id") or ""), f"%{entity.lower()}%", f"%{entity.lower()}%", harvested),
    )
    earlier = cur.fetchone()
    conn.close()

    if not earlier:
        return None
    try:
        t_now = datetime.fromisoformat(harvested.replace("Z", "+00:00"))
        t_early = datetime.fromisoformat(str(earlier["harvested_at"]).replace("Z", "+00:00"))
        days = max(1, (t_now.date() - t_early.date()).days)
        return f"EARLY SIGNAL · {days}D AHEAD"
    except Exception:
        return "EARLY SIGNAL"


def get_daily_diff_summary() -> Dict[str, Any]:
    """Builds the 4-tile 'What Changed Today' snapshot from the last 48 hours (120s TTL cache)."""
    cached = _cache_get("daily_diff", 120)
    if cached is not None:
        return cached
    conn = get_db_connection()
    cur = conn.cursor()

    cutoff_2d = (datetime.now(timezone.utc) - timedelta(days=2)).strftime("%Y-%m-%d")
    cur.execute("""
        SELECT id, title, summary, source, category, metrics, virality_score, harvested_at, link
        FROM stories
        WHERE harvested_at >= ?
        ORDER BY harvested_at DESC, virality_score DESC
        LIMIT 250
    """, (cutoff_2d,))
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    total_capital_m = 0.0
    deal_count = 0
    seen_deal_titles = set()
    cve_count = 0
    top_repo = None
    top_ripple = None

    for r in rows:
        title = r.get("title") or ""
        blob = f"{title} {r.get('summary') or ''} {r.get('metrics') or ''}"
        t_low = title.lower()
        cat_low = (r.get("category") or "").lower()

        if any(k in t_low for k in ("raises", "funding", "series ", "seed ", "round", "valuation", "fund")):
            amt = _parse_usd_millions(blob)
            if amt and amt >= 1.0 and t_low[:30] not in seen_deal_titles:
                seen_deal_titles.add(t_low[:30])
                total_capital_m += amt
                deal_count += 1

        if "cve-" in t_low or "cisa kev" in t_low or "zero-day" in t_low or "security" in cat_low:
            cve_count += 1

        if top_repo is None and (str(r.get("id") or "").startswith("gh_") or "github" in (r.get("source") or "").lower()):
            raw_repo = title.replace("GitHub Trending: ", "").strip()
            top_repo = {
                "id": r.get("id"),
                "title": (raw_repo[:61].rsplit(" ", 1)[0].rstrip(" ,;:-") + "...") if len(raw_repo) > 64 else raw_repo,
                "link": r.get("link") or f"/story/{r.get('id')}",
            }

        if top_ripple is None:
            rip_labels = [x[1] for x in RIPPLE_RULES.get(classify_sector_key(r), [])[:2]]
            raw_rip = title.strip()
            top_ripple = {
                "id": r.get("id"),
                "title": (raw_rip[:65].rsplit(" ", 1)[0].rstrip(" ,;:-") + "...") if len(raw_rip) > 68 else raw_rip,
                "sectors": " · ".join(rip_labels),
            }

    return _cache_set("daily_diff", {
        "capital_display": _format_usd_millions(total_capital_m) if total_capital_m > 0 else "$0M",
        "deal_count": deal_count,
        "active_cves": cve_count,
        "top_repo": top_repo,
        "top_ripple": top_ripple,
    })


def get_intel_dashboard_data() -> Dict[str, Any]:
    """Aggregates Funding Deals, Active CVEs, 6-Sector Heat Map, and Under-Reported Gems (300s TTL cache)."""
    cached = _cache_get("intel_dashboard", 300)
    if cached is not None:
        return cached
    conn = get_db_connection()
    cur = conn.cursor()
    # Query up to 14 days of stories so 3-day vs prior-3-day heat map has real history
    now_dt = datetime.now(timezone.utc)
    fourteen_days_ago = (now_dt - timedelta(days=14)).strftime("%Y-%m-%d")
    cur.execute("""
        SELECT id, title, summary, source, category, metrics, harvested_at, link, virality_score, primary_entity
        FROM stories
        WHERE harvested_at >= ?
        ORDER BY harvested_at DESC, virality_score DESC
        LIMIT 800
    """, (fourteen_days_ago,))
    all_rows = _dedupe_story_rows([dict(r) for r in cur.fetchall()])
    conn.close()

    # 1. Funding & Deal Flow (strictly actual funding/VC rounds, separating raised vs valuation)
    deals: List[Dict[str, Any]] = []
    capital_by_sector: Dict[str, float] = {}
    for r in all_rows:
        title = r.get("title") or ""
        t_low = title.lower()
        if not re.search(r"\b(raises|raised|funding|series\s+[a-f]|seed|round|investment|backed|leads)\b", t_low):
            continue
        raised_m, val_m = _extract_round_and_valuation(title, r.get("summary") or "")
        if not raised_m or raised_m < 1.0:
            continue
        sec_label = sector_label_for_key(classify_sector_key(r))
        capital_by_sector[sec_label] = capital_by_sector.get(sec_label, 0.0) + raised_m
        deals.append({
            "id": r.get("id"),
            "title": title,
            "amount_m": raised_m,
            "amount_display": _format_usd_millions(raised_m),
            "valuation_display": _format_usd_millions(val_m) if val_m else "—",
            "sector": sec_label,
            "source": r.get("source") or "External Wire",
            "date": str(r.get("harvested_at") or "")[:10],
            "link": r.get("link") if str(r.get("link") or "").lower().startswith(("http://", "https://")) else "",
            "convergence": int(r.get("convergence_count") or 1),
        })
    deals.sort(key=lambda d: (d["date"], d["amount_m"]), reverse=True)

    max_cap = max(capital_by_sector.values()) if capital_by_sector else 1.0
    sector_bars = [
        {
            "sector": k,
            "amount_display": _format_usd_millions(v),
            "pct": min(100, int((v / max_cap) * 100)),
        }
        for k, v in sorted(capital_by_sector.items(), key=lambda x: x[1], reverse=True)
    ]

    # 2. Active Zero-Day / CVE Threat Board
    cves: List[Dict[str, Any]] = []
    for r in all_rows:
        title = r.get("title") or ""
        blob = f"{title} {r.get('summary') or ''}"
        cve_match = re.search(r"\bCVE-\d{4}-\d+\b", blob, re.IGNORECASE)
        is_cisa = str(r.get("id") or "").startswith("cisa_") or "cisa" in (r.get("source") or "").lower()
        is_sec = classify_sector_key(r) == "security" and ("zero-day" in blob.lower() or "exploit" in blob.lower() or "vulnerability" in blob.lower())
        if cve_match or is_cisa or is_sec:
            cves.append({
                "id": r.get("id"),
                "cve_id": cve_match.group(0).upper() if cve_match else ("CISA KEV" if is_cisa else "ADVISORY"),
                "title": title,
                "summary": (r.get("summary") or "")[:180],
                "source": r.get("source") or "Security Wire",
                "date": str(r.get("harvested_at") or "")[:10],
                "link": r.get("link") if str(r.get("link") or "").lower().startswith(("http://", "https://")) else "",
            })

    # 3. 6-Sector Heat Map (Last 3 Days vs Prior 3 Days for real, non-zero momentum)
    three_days_ago = (now_dt - timedelta(days=3)).strftime("%Y-%m-%d")
    six_days_ago = (now_dt - timedelta(days=6)).strftime("%Y-%m-%d")

    heatmap: List[Dict[str, Any]] = []
    for sec_key, sec_label, _kws in CORE_SECTORS:
        this_w = [r for r in all_rows if classify_sector_key(r) == sec_key and str(r.get("harvested_at") or "")[:10] >= three_days_ago]
        prev_w = [r for r in all_rows if classify_sector_key(r) == sec_key and six_days_ago <= str(r.get("harvested_at") or "")[:10] < three_days_ago]
        total_sec = sum(1 for r in all_rows if classify_sector_key(r) == sec_key)
        c_now = len(this_w)
        c_prev = len(prev_w)
        if c_prev > 0:
            delta_pct = int(((c_now - c_prev) / c_prev) * 100)
        else:
            delta_pct = 100 if c_now > 0 else 0

        # Human-readable momentum label + bar width
        if delta_pct >= 100:
            status_label = "Surging"
        elif delta_pct >= 25:
            status_label = "Rising"
        elif delta_pct >= -10:
            status_label = "Steady"
        else:
            status_label = "Cooling"

        # Top entities & #1 top story driving this sector
        sec_ent_counts: Dict[str, int] = {}
        for r in this_w:
            pe = str(r.get("primary_entity") or "").strip()
            if pe and len(pe) >= 2 and pe.lower() not in ("technology ecosystem", "general", "unknown", "global"):
                sec_ent_counts[pe] = sec_ent_counts.get(pe, 0) + 1
        sec_top_entities = [k for k, _ in sorted(sec_ent_counts.items(), key=lambda x: x[1], reverse=True)[:3]]

        top_story = None
        if this_w:
            best = max(this_w, key=lambda x: int(x.get("virality_score") or 0))
            top_story = {"id": best.get("id"), "title": (best.get("title") or "")[:95]}

        heatmap.append({
            "key": sec_key,
            "sector": sec_label,
            "this_week": c_now,
            "prev_week": c_prev,
            "total_14d": total_sec,
            "delta_pct": delta_pct,
            "status_label": status_label,
            "bar_pct": min(100, max(15, int((c_now / max(1, c_prev)) * 35))) if c_prev else 65,
            "top_entities": sec_top_entities,
            "top_story": top_story,
        })

    # 4. Top Tracked Entities (links directly to /entity/{name})
    entity_counts: Dict[str, int] = {}
    for r in all_rows:
        pe = str(r.get("primary_entity") or "").strip()
        if pe and len(pe) >= 2 and pe.lower() not in ("technology ecosystem", "general", "unknown", "global"):
            entity_counts[pe] = entity_counts.get(pe, 0) + 1
    top_entities = [
        {"name": k, "count": v}
        for k, v in sorted(entity_counts.items(), key=lambda x: x[1], reverse=True)[:12]
    ]

    # 5. Under-Reported High-Signal Gems (high score/primary signal, <= 2 sources)
    under_reported: List[Dict[str, Any]] = []
    for r in all_rows:
        score = int(r.get("virality_score") or 0)
        conv = int(r.get("convergence_count") or 1)
        sid = str(r.get("id") or "").lower()
        if conv <= 2 and (score >= 76 or sid.startswith(("cisa_", "gh_", "arxiv_", "hf_"))):
            under_reported.append({
                "id": r.get("id"),
                "title": r.get("title"),
                "sector": sector_label_for_key(classify_sector_key(r)),
                "source": r.get("source") or "Primary Wire",
                "score": score,
                "date": str(r.get("harvested_at") or "")[:10],
                "link": r.get("link") if str(r.get("link") or "").lower().startswith(("http://", "https://")) else "",
            })

    return _cache_set("intel_dashboard", {
        "deals": deals[:25],
        "sector_bars": sector_bars,
        "cves": cves[:20],
        "heatmap": heatmap,
        "top_entities": top_entities,
        "under_reported": under_reported[:15],
    })


def get_entity_dossier(entity_name: str) -> Dict[str, Any]:
    """Builds a dedicated Company / Entity intelligence timeline from tech_vault.db."""
    clean_name = " ".join((entity_name or "").split()).strip()
    if not clean_name:
        return {"entity": "", "stories": [], "sectors": [], "related_entities": [], "total_mentions": 0}

    conn = get_db_connection()
    cur = conn.cursor()
    pattern = f"%{clean_name.lower()}%"
    cur.execute("""
        SELECT * FROM stories
        WHERE LOWER(primary_entity) LIKE ?
           OR LOWER(title) LIKE ?
           OR LOWER(summary) LIKE ?
        ORDER BY harvested_at DESC, virality_score DESC
        LIMIT 60
    """, (pattern, pattern, pattern))
    raw_rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    stories = _dedupe_story_rows(raw_rows)
    sectors = []
    related_entities = []
    for s in stories:
        sec = sector_label_for_key(classify_sector_key(s))
        if sec not in sectors:
            sectors.append(sec)
        pe = str(s.get("primary_entity") or "").strip()
        if pe and pe.lower() not in (clean_name.lower(), "technology ecosystem", "general", "unknown") and pe not in related_entities:
            related_entities.append(pe)

    return {
        "entity": clean_name,
        "total_mentions": len(stories),
        "sectors": sectors,
        "related_entities": related_entities[:8],
        "stories": stories[:30],
    }


def warm_all_intel_caches() -> None:
    """Pre-warms all dashboard caches in background so visitors never hit cold latency."""
    try:
        get_daily_diff_summary()
        get_intel_dashboard_data()
        from velocity import compute_trend_velocity
        compute_trend_velocity()
        from alpha_tracker import get_lead_time_analytics
        get_lead_time_analytics(days=30)
    except Exception as err:
        print(f"[CACHE WARMUP] Notice: {err}")
