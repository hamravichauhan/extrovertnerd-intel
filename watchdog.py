#!/usr/bin/env python3
"""
System Watchdog & Health Telemetry Engine
Monitors pipeline integrity, feed reachability, vault health, Telegram APIs, and sends emergency alerts.
"""

import os
import sys
import json
import time
import shutil
import sqlite3
import requests
from datetime import datetime, timezone
from typing import Dict, Any, Optional

from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

from config import DATA_DIR
try:
    from vault import DB_PATH as VAULT_DB_PATH
except Exception:
    VAULT_DB_PATH = os.path.join(DATA_DIR, "tech_vault.db")

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_PRO_BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_ADMIN_CHAT_ID") or os.getenv("TELEGRAM_CHAT_ID", "")

HEALTH_FILE = os.path.join(DATA_DIR, "health_status.json")
WATCHDOG_FILE = os.path.join(DATA_DIR, "watchdog_status.json")

# Core feeds for connectivity sampling
PROBE_FEEDS = [
    ("HackerNews", "https://news.ycombinator.com/rss"),
    ("TechCrunch", "https://techcrunch.com/feed/"),
    ("TheVerge", "https://www.theverge.com/rss/index.xml"),
]


def send_alert(message: str, severity: str = "WARNING") -> bool:
    """Dispatches an urgent alert message ONLY to configured Telegram Admin chat (never VIP subscriber channels)."""
    token = os.getenv("TELEGRAM_BOT_TOKEN") or TELEGRAM_BOT_TOKEN
    chat_id = (os.getenv("TELEGRAM_ADMIN_CHAT_ID") or os.getenv("TELEGRAM_CHAT_ID") or TELEGRAM_CHAT_ID).strip()

    if not token or not chat_id:
        print(f"[Watchdog Alert | {severity}] (No Telegram token/chat configured): {message}")
        return False

    payload_text = (
        f"*[SYSTEM ALERT: {severity.upper()}]*\n"
        f"Timestamp: `{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}`\n\n"
        f"{message}"
    )

    try:
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        resp = requests.post(
            url,
            json={"chat_id": chat_id, "text": payload_text, "parse_mode": "Markdown"},
            timeout=8
        )
        if resp.status_code == 200:
            print(f"[Watchdog] Dispatched alert to Telegram ({chat_id}): {severity}")
            return True
        else:
            print(f"[Watchdog Alert Error] Telegram API responded {resp.status_code}: {resp.text}")
            return False
    except Exception as e:
        print(f"[Watchdog Alert Error] Failed to send Telegram alert: {e}")
        return False


def check_vault_health() -> Dict[str, Any]:
    """Inspects SQLite Vault integrity and record counts."""
    db_path = VAULT_DB_PATH
    if not os.path.exists(db_path):
        return {"status": "INITIALIZING", "message": "Database file not yet created", "stories": 0}

    try:
        conn = sqlite3.connect(db_path, timeout=15.0)
        conn.execute("PRAGMA busy_timeout=15000;")
        cur = conn.cursor()

        # Check tables
        cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = [row[0] for row in cur.fetchall()]

        counts = {}
        for table in ["stories", "story_arcs", "subscribers"]:
            if table in tables:
                cur.execute(f"SELECT COUNT(*) FROM {table}")
                counts[table] = cur.fetchone()[0]
            else:
                counts[table] = 0

        return {
            "status": "HEALTHY",
            "tables": tables,
            "counts": counts
        }
    except Exception as e:
        return {"status": "ERROR", "error": str(e)}
    finally:
        if "conn" in locals() and conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def check_feed_connectivity() -> Dict[str, Any]:
    """Probes top RSS feeds to ensure network access and RSS parser health."""
    results = {}
    for name, url in PROBE_FEEDS:
        t0 = time.time()
        try:
            resp = requests.get(url, timeout=5, headers={"User-Agent": "ExtrovertNerdWatchdog/1.0"})
            elapsed_ms = round((time.time() - t0) * 1000, 1)
            results[name] = {
                "status": "UP" if resp.status_code == 200 else f"HTTP_{resp.status_code}",
                "latency_ms": elapsed_ms
            }
        except Exception as e:
            results[name] = {"status": "DOWN", "error": str(e)[:60]}

    online_count = sum(1 for r in results.values() if r.get("status") == "UP")
    overall = "HEALTHY" if online_count >= 2 else "DEGRADED" if online_count > 0 else "DOWN"

    return {
        "overall": overall,
        "online": online_count,
        "total": len(PROBE_FEEDS),
        "probes": results
    }


def check_telegram_bot() -> Dict[str, Any]:
    """Validates Telegram Bot token credentials."""
    token = os.getenv("TELEGRAM_BOT_TOKEN") or TELEGRAM_BOT_TOKEN
    if not token:
        return {"status": "DISABLED", "message": "No TELEGRAM_BOT_TOKEN set"}

    try:
        url = f"https://api.telegram.org/bot{token}/getMe"
        resp = requests.get(url, timeout=6)
        if resp.status_code == 200:
            data = resp.json().get("result", {})
            return {
                "status": "HEALTHY",
                "username": f"@{data.get('username')}",
                "first_name": data.get("first_name"),
                "can_join_groups": data.get("can_join_groups", False),
                "can_read_all_group_messages": data.get("can_read_all_group_messages", False)
            }
        else:
            return {"status": "AUTH_FAILED", "http_code": resp.status_code}
    except Exception as e:
        return {"status": "UNREACHABLE", "error": str(e)}


def check_visual_engine() -> Dict[str, Any]:
    """Tests if the procedural visual generator functions properly."""
    try:
        from procedural_visual import generate_procedural_backdrop

        test_path = generate_procedural_backdrop(
            category="AI",
            title="Watchdog Verification Telemetry Diagnostic Check",
            story_id="_health_check_test"
        )
        if test_path and os.path.exists(test_path):
            size = os.path.getsize(test_path)
            try:
                os.remove(test_path)
            except Exception:
                pass
            return {"status": "HEALTHY", "generated_bytes": size}
        else:
            return {"status": "FAILED", "message": "generate_procedural_backdrop returned invalid path"}
    except Exception as e:
        return {"status": "ERROR", "error": str(e)}


def check_disk_space() -> Dict[str, Any]:
    """Inspects storage capacity."""
    try:
        total, used, free = shutil.disk_usage(DATA_DIR)
        return {
            "status": "HEALTHY" if (free / total) > 0.05 else "LOW_DISK",
            "total_gb": round(total / (1024**3), 2),
            "free_gb": round(free / (1024**3), 2),
            "free_pct": round((free / total) * 100, 1)
        }
    except Exception as e:
        return {"status": "UNKNOWN", "error": str(e)}


def run_full_diagnostics(silent: bool = False) -> Dict[str, Any]:
    """Runs all checks, writes telemetry to health_status.json, and returns results."""
    t_start = datetime.now(timezone.utc)
    
    vault_status = check_vault_health()
    feeds_status = check_feed_connectivity()
    telegram_status = check_telegram_bot()
    visual_status = check_visual_engine()
    disk_status = check_disk_space()

    # Determine overall system health
    issues = []
    if vault_status.get("status") == "ERROR":
        issues.append(f"Vault Error: {vault_status.get('error')}")
    if feeds_status.get("overall") == "DOWN":
        issues.append("External news feeds unreachable")
    if telegram_status.get("status") == "AUTH_FAILED":
        issues.append("Telegram Bot Token is invalid or revoked")
    if visual_status.get("status") in ["FAILED", "ERROR"]:
        issues.append(f"Visual Generator Failure: {visual_status.get('error')}")
    if disk_status.get("status") == "LOW_DISK":
        issues.append(f"Low Disk Space: only {disk_status.get('free_pct')}% free")

    overall = "CRITICAL" if len(issues) >= 2 else "DEGRADED" if len(issues) == 1 else "HEALTHY"

    report = {
        "timestamp": t_start.isoformat(),
        "status": overall,
        "issues": issues,
        "components": {
            "vault": vault_status,
            "feeds": feeds_status,
            "telegram": telegram_status,
            "visual_engine": visual_status,
            "storage": disk_status
        }
    }

    try:
        from vault import atomic_write_json
        atomic_write_json(WATCHDOG_FILE, report)
    except Exception as e:
        print(f"[Watchdog] Error persisting watchdog status: {e}")

    if not silent:
        print("\n" + "="*60)
        print(f" [WATCHDOG] SYSTEM DIAGNOSTIC REPORT [{overall}]")
        print("="*60)
        print(f" Timestamp:      {report['timestamp']}")
        print(f" Vault Status:   {vault_status.get('status')} | Stories: {vault_status.get('counts', {}).get('stories', 0)}")
        print(f" Feed Network:   {feeds_status.get('overall')} ({feeds_status.get('online')}/{feeds_status.get('total')} online)")
        print(f" Telegram Bot:   {telegram_status.get('status')} ({telegram_status.get('username', 'N/A')})")
        print(f" Visual Engine:  {visual_status.get('status')}")
        print(f" Storage:        {disk_status.get('free_gb', 'N/A')} GB Free ({disk_status.get('free_pct', 'N/A')}%)")
        if issues:
            print("\n [ISSUES DETECTED]:")
            for iss in issues:
                print(f"   - {iss}")
        print("="*60 + "\n")

    return report


def record_pipeline_heartbeat(status: str, story_count: int = 0, error: Optional[str] = None):
    """Called by pipeline.py or scheduler.py after an execution run."""
    current = {}
    if os.path.exists(HEALTH_FILE):
        try:
            with open(HEALTH_FILE, "r", encoding="utf-8") as f:
                current = json.load(f)
        except Exception:
            pass

    current["last_pipeline_run"] = datetime.now(timezone.utc).isoformat()
    current["last_pipeline_status"] = status
    current["last_pipeline_stories_processed"] = story_count
    if error:
        current["last_pipeline_error"] = str(error)
        send_alert(f"Autonomous Pipeline Failed:\n`{error}`", severity="CRITICAL")
    elif status == "SUCCESS":
        current.pop("last_pipeline_error", None)

    try:
        from vault import atomic_write_json
        atomic_write_json(HEALTH_FILE, current)
    except Exception:
        pass


if __name__ == "__main__":
    args = sys.argv[1:]
    cmd = args[0] if args else "check"

    if cmd == "check":
        silent = "--silent" in args
        rep = run_full_diagnostics(silent=silent)
        if rep["status"] == "CRITICAL":
            sys.exit(1)
        sys.exit(0)

    elif cmd == "status":
        if os.path.exists(HEALTH_FILE):
            with open(HEALTH_FILE, "r", encoding="utf-8") as f:
                print(f.read())
        else:
            print("No health record found. Run `python watchdog.py check` first.")

    elif cmd == "alert":
        msg = args[1] if len(args) > 1 else "Watchdog Test Alert"
        ok = send_alert(msg, severity="WARNING")
        sys.exit(0 if ok else 1)

    else:
        print(f"Usage: python watchdog.py [check|status|alert <message>]")
