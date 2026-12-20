import os
import time
import html
import json
import urllib.parse
import requests
from typing import List, Dict, Any, Optional
from config import get_deterministic_id
from vault import get_db_connection
from platforms.telegram_pro.config import TELEGRAM_PRO_BOT_TOKEN, get_channel_for_category, NICHE_CATALOG
from platforms.telegram_pro.visual_card import generate_briefing_card
from platforms.telegram_pro.share_sheet import build_share_payloads
from platforms.telegram_pro.tailored_formatters import (
    format_tailored_alert,
    build_tailored_keyboard,
    CHANNEL_PROFILES
)
from security import mask_secret

TELEGRAM_API_BASE = "https://api.telegram.org/bot"
_DISPATCH_INIT_DB_PATH: Optional[str] = None


def get_stable_story_id(story: Dict[str, Any]) -> str:
    """Returns a deterministic, process-stable story identifier for cross-engine deduplication."""
    raw_id = str(story.get("id") or "").strip()
    if raw_id:
        return raw_id
    seed = str(story.get("link") or story.get("title") or "")
    return f"story_{get_deterministic_id(seed)}"


def init_dispatch_db():
    """Initializes channel dispatches ledger to prevent duplicate posts across cycles."""
    global _DISPATCH_INIT_DB_PATH
    import vault as _v
    cur_db = _v.DB_PATH
    if _DISPATCH_INIT_DB_PATH == cur_db and os.path.exists(cur_db):
        return
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
        CREATE TABLE IF NOT EXISTS channel_dispatches (
            story_id TEXT,
            channel_id TEXT,
            dispatched_at TEXT,
            virality_score INTEGER,
            PRIMARY KEY (story_id, channel_id)
        );
        """)
        conn.commit()
        _DISPATCH_INIT_DB_PATH = cur_db
    finally:
        conn.close()


def is_story_dispatched(story_id: str, channel_id: str) -> bool:
    """Verifies whether a story was already routed (or claimed in-flight) to a specific channel."""
    init_dispatch_db()
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM channel_dispatches WHERE story_id = ? AND channel_id = ?", (story_id, channel_id))
        return bool(cur.fetchone())
    finally:
        conn.close()


def claim_story_dispatch(story_id: str, channel_id: str, score: int = 0) -> bool:
    """Atomically claims a (story_id, channel_id) slot BEFORE sending to prevent concurrent duplicate sends."""
    init_dispatch_db()
    conn = get_db_connection()
    try:
        now_str = time.strftime("%Y-%m-%d %H:%M:%S")
        cur = conn.execute("""
            INSERT OR IGNORE INTO channel_dispatches (story_id, channel_id, dispatched_at, virality_score)
            VALUES (?, ?, ?, ?)
        """, (story_id, channel_id, now_str, score))
        conn.commit()
        return (cur.rowcount or 0) == 1
    finally:
        conn.close()


def release_story_dispatch_claim(story_id: str, channel_id: str) -> None:
    """Releases a dispatch claim when delivery failed cleanly before any message/photo was sent."""
    init_dispatch_db()
    conn = get_db_connection()
    try:
        conn.execute("DELETE FROM channel_dispatches WHERE story_id = ? AND channel_id = ?", (story_id, channel_id))
        conn.commit()
    finally:
        conn.close()


def record_story_dispatch(story_id: str, channel_id: str, score: int = 0):
    """Logs successful dispatch into persistent tech vault ledger."""
    init_dispatch_db()
    conn = get_db_connection()
    try:
        now_str = time.strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("""
            INSERT OR REPLACE INTO channel_dispatches (story_id, channel_id, dispatched_at, virality_score)
            VALUES (?, ?, ?, ?)
        """, (story_id, channel_id, now_str, score))
        conn.commit()
    finally:
        conn.close()


def get_niche_key_for_channel_id(ch_id: str) -> str:
    """Finds catalog key matching channel_id with fallback to ALL_ACCESS."""
    for key, spec in NICHE_CATALOG.items():
        if str(spec.get("channel_id")) == str(ch_id):
            return key
    return "ALL_ACCESS"


def build_channel_post_keyboard(story: Dict[str, Any]) -> Dict[str, Any]:
    """Builds minimal 1-row inline buttons: Ask AI, Read on Web, and PDF Dossier."""
    title = story.get("title", "Tech News")
    full_sid = str(story.get("id") or str(abs(hash(title))))
    sid = full_sid[:12]
    portal_base = (os.getenv("PUBLIC_PORTAL_URL") or "https://extrovertnerd.ravichauhanbhai26.workers.dev").strip().rstrip("/")
    story_url = f"{portal_base}/story/{full_sid}" if story.get("id") else portal_base

    return {
        "inline_keyboard": [[
            {"text": "[Ask AI]", "url": f"https://t.me/extrovertNerd_news_bot?start=ask_{sid}"},
            {"text": "[Read on Web]", "url": story_url},
            {"text": "[PDF]", "url": f"https://t.me/extrovertNerd_news_bot?start=pdf_{sid}"},
        ]]
    }


def _tg_post_with_retry(url: str, *, json_payload: Any = None, data_payload: Any = None, files_path: Optional[str] = None, files_field: str = "photo", timeout: int = 10):
    """Executes one Telegram API POST with single 429 Retry-After handling (capped at 5s)."""
    for attempt in range(2):
        if files_path:
            with open(files_path, "rb") as fh:
                res = requests.post(url, data=data_payload, files={files_field: fh}, timeout=timeout)
        else:
            res = requests.post(url, data=data_payload, json=json_payload, timeout=timeout)
        if res.status_code == 429 and attempt == 0:
            try:
                retry_after = min(5.0, float(res.json().get("parameters", {}).get("retry_after", 2)))
            except Exception:
                retry_after = 2.0
            time.sleep(max(0.5, retry_after))
            continue
        return res
    return res


def send_telegram_alert(
    channel_id: str,
    text: str,
    image_path: Optional[str] = None,
    image_url: Optional[str] = None,
    reply_markup: Optional[Dict[str, Any]] = None
) -> bool:
    """Safely dispatches an alert (with photo and inline buttons if available) to a private Telegram channel."""
    if not TELEGRAM_PRO_BOT_TOKEN or not channel_id:
        return False

    # If photo exists and text fits cleanly within 1000 chars, send as photo caption
    if image_path and os.path.exists(image_path) and len(text) <= 1000:
        try:
            url = f"{TELEGRAM_API_BASE}{TELEGRAM_PRO_BOT_TOKEN}/sendPhoto"
            data_payload = {"chat_id": channel_id, "caption": text, "parse_mode": "HTML"}
            if reply_markup:
                data_payload["reply_markup"] = json.dumps(reply_markup)

            res = _tg_post_with_retry(url, data_payload=data_payload, files_path=image_path, files_field="photo", timeout=12)
            if res.status_code == 200:
                return True
        except Exception as e:
            print(f"[-] Photo caption dispatch error ({channel_id}): {e}")

    # If text is rich (>1000 chars with ASCII blueprint), send visual card first
    photo_sent = False
    if image_path and os.path.exists(image_path) and len(text) > 1000:
        try:
            url = f"{TELEGRAM_API_BASE}{TELEGRAM_PRO_BOT_TOKEN}/sendPhoto"
            p_res = _tg_post_with_retry(url, data_payload={"chat_id": channel_id}, files_path=image_path, files_field="photo", timeout=10)
            photo_sent = (p_res.status_code == 200)
        except Exception:
            pass

    # Send full rich message via sendMessage (supports up to 4096 chars)
    url = f"{TELEGRAM_API_BASE}{TELEGRAM_PRO_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": channel_id,
        "text": text[:4000],
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup

    try:
        res = _tg_post_with_retry(url, json_payload=payload, timeout=10)
        if res.status_code == 200:
            return True
        else:
            print(f"[-] Telegram dispatch notice ({channel_id}): status {res.status_code} ({res.text})")
            # If the companion photo already landed in the channel, keep it marked to prevent duplicate photo floods
            return photo_sent
    except Exception as e:
        print(f"[-] Telegram dispatch error for channel {channel_id}: {e}")
        return photo_sent


def send_telegram_document(
    channel_id: str,
    document_path: str,
    caption: str = ""
) -> bool:
    """Dispatches an executive PDF dossier or file directly to a Telegram channel."""
    if not TELEGRAM_PRO_BOT_TOKEN or not channel_id or not os.path.exists(document_path):
        return False
    try:
        url = f"{TELEGRAM_API_BASE}{TELEGRAM_PRO_BOT_TOKEN}/sendDocument"
        with open(document_path, "rb") as f:
            res = requests.post(
                url,
                data={"chat_id": channel_id, "caption": caption[:1020], "parse_mode": "HTML"},
                files={"document": f},
                timeout=25
            )
        return res.status_code == 200
    except Exception as e:
        print(f"[-] Telegram document dispatch error ({channel_id}): {e}")
        return False


def format_pro_alert(story: Dict[str, Any]) -> str:
    """Formats a crisp, mobile-first Axios/Bloomberg intelligence card for Telegram subscribers."""
    cat = (story.get("category") or "TECH").upper()
    title = (story.get("title") or "").strip()
    summary = (story.get("summary") or "").strip()
    covered_by = story.get("covered_by", story.get("source", "Verified Wire"))
    score = story.get("virality_score", 0)
    why = (story.get("why_it_matters") or "").strip()
    link = (story.get("link") or "").strip()
    urgency = story.get("urgency", "STANDARD")
    key_devs = story.get("key_developments", [])
    exec_impact = story.get("executive_impact", {})

    badge = "<b>CRITICAL</b>" if urgency == "CRITICAL" else f"<b>{html.escape(cat)}</b>"
    msg = f"{badge} · <code>Signal {score}/100</code>\n"
    msg += f"<b>{html.escape(title)}</b>\n\n"

    # 1. What happened (concise bullets or 2-sentence summary)
    if key_devs and isinstance(key_devs, list):
        msg += "\n".join(f"• {html.escape(str(d))}" for d in key_devs[:2]) + "\n"
    elif summary:
        msg += f"{html.escape(summary[:280])}\n"

    # 2. Inline extracted hard metrics
    metrics = story.get("metrics")
    if isinstance(metrics, str):
        try:
            metrics = json.loads(metrics)
        except Exception:
            metrics = [metrics]
    if metrics:
        clean_m = [f"<code>{html.escape(str(m))}</code>" for m in metrics[:3]]
        msg += f"<b>Numbers:</b> {' · '.join(clean_m)}\n"

    # 3. Highlighted AI Takeaway (prioritize ZeroGPU why_it_matters over static template)
    if isinstance(exec_impact, str):
        try:
            exec_impact = json.loads(exec_impact)
        except Exception:
            exec_impact = None

    takeaway = why or (exec_impact.get("developer_engineer") if isinstance(exec_impact, dict) else "")
    if takeaway:
        msg += f"\n<blockquote><b>Why it matters:</b> {html.escape(str(takeaway)[:360])}</blockquote>\n"

    # 4. Compact Story Arc line (only if multi-chapter)
    arc_timeline = story.get("arc_timeline")
    if isinstance(arc_timeline, str):
        try:
            arc_timeline = json.loads(arc_timeline)
        except Exception:
            arc_timeline = []
    if arc_timeline and len(arc_timeline) > 1:
        chapter = story.get("arc_chapter", len(arc_timeline))
        msg += f"\n<i>Saga: Chapter {chapter} of {len(arc_timeline)}</i>"

    # 5. Clean source attribution
    from platforms.telegram_pro.config import safe_tg_href
    safe_lnk = safe_tg_href(link)
    if safe_lnk:
        msg += f"\nSource: <a href='{safe_lnk}'>{html.escape(covered_by)}</a>"
    else:
        msg += f"\nSource: {html.escape(covered_by)}"
    return msg.strip()


def dispatch_high_signal_stories(
    stories: List[Dict[str, Any]],
    min_score: int = 50,
    max_per_channel: int = 4
) -> Dict[str, Any]:
    """
    Scans analyzed stories and routes high-signal stories to their designated niche channel.
    Guarantees deduplication across 24/7 autonomous cycles and triggers instant Pro pagers.
    Operates in isolated sandbox: errors on one channel never affect other channels or the main pipeline.
    """
    from platforms.telegram_pro.threshold_pager import notify_pager_subscribers

    stats = {
        "routed": 0,
        "skipped_duplicate": 0,
        "skipped_no_channel": 0,
        "paged_subscribers": 0,
        "failed": 0,
        "by_channel": {}
    }

    # Group qualified stories by channel
    channel_buckets: Dict[str, List[Dict[str, Any]]] = {}
    for story in stories:
        score = story.get("virality_score", 0)
        if score < min_score:
            continue

        category = story.get("category", "")
        channel_id = get_channel_for_category(category)
        if not channel_id:
            stats["skipped_no_channel"] += 1
            continue

        channel_buckets.setdefault(channel_id, []).append(story)

    # Sort each bucket by virality score descending and dispatch top stories
    vip_channel = NICHE_CATALOG["ALL_ACCESS"]["channel_id"]

    for ch_id, ch_stories in channel_buckets.items():
        ch_key = get_niche_key_for_channel_id(ch_id)
        sorted_stories = sorted(ch_stories, key=lambda s: s.get("virality_score", 0), reverse=True)

        dispatched_in_channel = 0
        for s in sorted_stories:
            if dispatched_in_channel >= max_per_channel:
                break

            sid = get_stable_story_id(s)

            # 24/7 Atomic Claim-Before-Send Deduplication Guard
            if not claim_story_dispatch(sid, ch_id, int(s.get("virality_score", 0))):
                stats["skipped_duplicate"] += 1
                continue

            alert_text = format_tailored_alert(s, channel_key=ch_key)
            img_path = s.get("image_path")
            img_url = s.get("image_url") or s.get("lead_image_url")

            # Auto-generate dynamic dark-mode visual intelligence card if no custom photo
            if not img_path or not os.path.exists(img_path):
                try:
                    img_path = generate_briefing_card(s, channel_key=ch_key)
                except Exception as e:
                    print(f"[-] Visual card generation notice: {e}")

            kb = build_tailored_keyboard(s, channel_key=ch_key)

            success = send_telegram_alert(ch_id, alert_text, image_path=img_path, image_url=img_url, reply_markup=kb)
            if success:
                stats["routed"] += 1
                dispatched_in_channel += 1
                stats["by_channel"][ch_id] = stats["by_channel"].get(ch_id, 0) + 1

                # Trigger Bespoke Signal Pager for matching Pro subscribers
                try:
                    paged = notify_pager_subscribers(s)
                    stats["paged_subscribers"] += paged
                except Exception as p_err:
                    print(f"[-] Pager notification notice: {p_err}")

                # Also mirror top breaking story to ALL_ACCESS VIP channel atomically
                if vip_channel and vip_channel != ch_id and claim_story_dispatch(sid, vip_channel, int(s.get("virality_score", 0))):
                    vip_text = format_tailored_alert(s, channel_key="ALL_ACCESS")
                    vip_kb = build_tailored_keyboard(s, channel_key="ALL_ACCESS")
                    vip_sent = send_telegram_alert(vip_channel, vip_text, image_path=img_path, image_url=img_url, reply_markup=vip_kb)
                    if not vip_sent:
                        release_story_dispatch_claim(sid, vip_channel)
            else:
                release_story_dispatch_claim(sid, ch_id)
                stats["failed"] += 1

    return stats


if __name__ == "__main__":
    test_story = {
        "title": "Quantum Error Correction Thresholds Surpassed in Cryogenic Trials",
        "category": "Quantum Tech",
        "summary": "Researchers achieve 99.9% gate fidelity using superconducting qubits.",
        "why_it_matters": "Fundamental leap toward commercially viable fault-tolerant quantum algorithms.",
        "source": "Nature Physics / Lab Wire",
        "virality_score": 92,
        "link": "https://nature.com/articles/sample"
    }
    card = format_pro_alert(test_story)
    print("Sample Pro Alert Card:")
    print(card)
