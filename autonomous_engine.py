#!/usr/bin/env python3
"""
ExtrovertNerd Autonomous 24/7 Ingestion & Multi-Channel Dispatch Engine
Orchestrates continuous, self-healing intelligence operations:
1. Multi-Source Ingestion: Live RSS, Hacker News, Hugging Face, arXiv, Space/DeepTech.
2. 5-Pillar Refinement: Quantitative metrics extraction, key quotes, anti-clickbait.
3. Chronological Story Arc Tracking: Historical predecessor linking & saga numbering.
4. Permanent Vault Preservation: 100% data indexing in SQLite tech_vault.db.
5. High-Signal Multi-Channel Routing: Monospace ASCII blueprints & conviction voting.
6. Bespoke Signal Pager: Real-time private DM alerts for breached Pro thresholds.
7. 24/7 Deduplication: Absolute guarantee of zero duplicate posts within 72 hours.
8. System Health Telemetry: Health status json updates and cycle metrics.

STRICT CONSTRAINTS:
- ZERO EMOJIS in all logs, terminal outputs, and channel dispatches.
- ZERO mentions of forbidden keyword; 100% ExtrovertNerd branded.
"""

import os
import sys
import time
import json
import signal
import argparse
import threading
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
from dotenv import load_dotenv
load_dotenv(os.path.join(BASE_DIR, ".env"))

from config import DATA_DIR
from collectors import collect_all_sources
from intelligence import cluster_and_enrich_stories, assign_tiers
from timeline import link_chronological_story_arcs
from data_refiner import batch_refine_high_signal_stories
from vault import save_stories_to_vault, get_vault_stats, get_db_connection, acquire_process_lock, release_process_lock, atomic_write_json
from platforms.telegram_pro.dispatcher import dispatch_high_signal_stories
from platforms.telegram_pro.churn_manager import run_churn_cycle
from velocity import compute_trend_velocity
from alpha_tracker import record_pre_viral_signal, confirm_mainstream_pickup

HEALTH_FILE = os.path.join(DATA_DIR, "health_status.json")
MAINSTREAM_SOURCES = ("techcrunch", "reuters", "bloomberg", "wired", "verge", "arstechnica", "cnbc", "ft")


def prune_old_media_assets(days: int = 10) -> Dict[str, int]:
    """
    Deletes local image/audio/PDF files older than `days` days while keeping
    100% of story text, metrics, quotes, and source URLs in tech_vault.db.
    """
    from config import BASE_DIR, DOWNLOAD_DIR, DATA_DIR
    cutoff = time.time() - (days * 86400)
    target_dirs = [
        DOWNLOAD_DIR,
        os.path.join(BASE_DIR, "instagram_posts"),
        os.path.join(BASE_DIR, "static", "audio"),
        os.path.join(BASE_DIR, "static", "cards"),
        os.path.join(DATA_DIR, "exports", "b2b_reports"),
        os.path.join(DATA_DIR, "exports", "linkedin"),
        os.path.join(DATA_DIR, "exports", "story_dossiers"),
        os.path.join(DATA_DIR, "exports", "pro_reports"),
        os.path.join(DATA_DIR, "exports", "twitter"),
        os.path.join(DATA_DIR, "exports", "newsletter"),
    ]
    files_deleted = 0
    for d in target_dirs:
        if not os.path.isdir(d):
            continue
        for fname in os.listdir(d):
            fpath = os.path.join(d, fname)
            if not os.path.isfile(fpath):
                continue
            try:
                if os.path.getmtime(fpath) < cutoff:
                    os.remove(fpath)
                    files_deleted += 1
            except Exception:
                pass

    rows_cleared = 0
    try:
        from vault import get_db_connection
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE stories
            SET image_path = NULL
            WHERE image_path IS NOT NULL
              AND harvested_at < datetime('now', ?)
            """,
            (f"-{int(days)} days",),
        )
        rows_cleared = cur.rowcount or 0
        conn.commit()
        conn.close()
    except Exception:
        pass

    return {"files_deleted": files_deleted, "rows_cleared": rows_cleared}


def notify_admin_failure(error_msg: str) -> None:
    """Sends a zero-emoji failure alert to Telegram Admin or Slack when an autonomous cycle fails."""
    alert_text = f"[EXTROVERTNERD ENGINE ALERT]\nAutonomous cycle failed:\n{error_msg}"
    bot_token = (os.getenv("TELEGRAM_PRO_BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN", "")).strip()
    admin_chat = (os.getenv("TELEGRAM_ADMIN_CHAT_ID") or os.getenv("TELEGRAM_VIP_CHANNEL_ID", "")).strip()
    if bot_token and admin_chat:
        try:
            import requests
            requests.post(
                f"https://api.telegram.org/bot{bot_token}/sendMessage",
                json={"chat_id": admin_chat, "text": alert_text},
                timeout=8
            )
        except Exception:
            pass
    slack_url = os.getenv("SLACK_WEBHOOK_URL", "").strip()
    if slack_url:
        try:
            from platforms.slack.dispatcher import dispatch_slack_briefing
            dispatch_slack_briefing("Autonomous Engine Failure", error_msg, webhook_url=slack_url)
        except Exception:
            pass


def check_and_dispatch_scheduled_editions(dry_run: bool = False, force: bool = False) -> List[str]:
    """
    Evaluates whether the current time matches any of the 4 daily scheduled slots:
    - 03:00 UTC / 08:30 IST: MORNING_PULSE
    - 08:00 UTC / 13:30 IST: MIDDAY_PULSE
    - 14:00 UTC / 19:30 IST: EVENING_DIGEST
    - 17:00 UTC / 22:30 IST: NIGHTLY_TOP10

    When a slot's daily window has arrived and has not been dispatched today,
    it synthesizes and dispatches the multi-asset package to Telegram.
    """
    from morning_pulse_engine import (
        DAILY_EDITIONS,
        is_daily_edition_dispatched,
        dispatch_scheduled_edition
    )
    from platforms.telegram_pro.config import NICHE_CATALOG

    now = datetime.now(timezone.utc)
    today_str = now.strftime("%Y-%m-%d")
    channel_id = (
        os.getenv("TELEGRAM_VIP_CHANNEL_ID")
        or os.getenv("TELEGRAM_CHANNEL_VIP")
        or NICHE_CATALOG["ALL_ACCESS"]["channel_id"]
    )
    if not channel_id:
        return []

    dispatched = []
    # Evaluate slots in reverse chronological order to find the latest eligible slot
    for slot_code in reversed(list(DAILY_EDITIONS.keys())):
        meta = DAILY_EDITIONS[slot_code]
        t_parts = [int(p) for p in meta["utc_time"].split(":")]
        target_hour, target_min = t_parts[0], t_parts[1]
        target_dt = now.replace(hour=target_hour, minute=target_min, second=0, microsecond=0)

        if now >= target_dt or force:
            if not is_daily_edition_dispatched(today_str, slot_code, channel_id) or force:
                print(f"\n[Scheduled Edition Trigger] Time {now.strftime('%H:%M UTC')} >= target {meta['utc_time']} UTC. Triggering {slot_code} ({meta['slot_label']})...")
                if dry_run:
                    print(f"    [Dry-Run Active] Skipping live network broadcast for {slot_code}.")
                    dispatched.append(f"{slot_code} (dry-run)")
                else:
                    res = dispatch_scheduled_edition(slot_code=slot_code, target_channel_id=channel_id, force=force)
                    if res.get("success"):
                        dispatched.append(slot_code)
                break  # Fire the active slot

    # Also evaluate 3x daily Public Channel slots (@extrovertnerd)
    try:
        from public_channel_engine import PUBLIC_SLOTS, dispatch_public_scheduled_edition
        for pub_slot, pub_meta in reversed(list(PUBLIC_SLOTS.items())):
            t_parts = [int(p) for p in pub_meta["utc_time"].split(":")]
            target_dt = now.replace(hour=t_parts[0], minute=t_parts[1], second=0, microsecond=0)
            if now >= target_dt or force:
                pub_res = dispatch_public_scheduled_edition(slot_code=pub_slot, dry_run=dry_run, force=force)
                if pub_res.get("success") and not pub_res.get("skipped"):
                    dispatched.append(f"PUBLIC_{pub_slot}")
                break
    except Exception as pub_err:
        print(f"[Public Channel Edition Notice] {pub_err}")

    return dispatched


def run_alpha_tracking_step(stories: List[Dict[str, Any]]) -> Dict[str, int]:
    """Records surging pre-viral keywords and confirms mainstream pickup in alpha_tracker."""
    flagged = 0
    confirmed = 0
    try:
        trends = compute_trend_velocity(hours_recent=48)
        for t in trends[:10]:
            ratio = float(t.get("velocity_ratio", 0))
            kw = str(t.get("keyword", "")).strip().lower()
            if kw and ratio >= 2.0:
                record_pre_viral_signal(kw, ratio)
                flagged += 1
        for s in stories:
            src = str(s.get("source", "")).lower()
            if any(m in src for m in MAINSTREAM_SOURCES):
                title_blob = f"{s.get('title', '')} {s.get('primary_entity', '')}".lower()
                for t in trends[:10]:
                    kw = str(t.get("keyword", "")).strip().lower()
                    if kw and len(kw) >= 3 and kw in title_blob:
                        if confirm_mainstream_pickup(kw):
                            confirmed += 1
    except Exception:
        pass
    return {"flagged": flagged, "confirmed": confirmed}


def update_health_telemetry(cycle_stats: Dict[str, Any]):
    """Records real-time operational health and execution telemetry atomically."""
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        telemetry = {
            "last_cycle_timestamp": datetime.now(timezone.utc).isoformat(),
            "status": "HEALTHY" if cycle_stats.get("status") == "SUCCESS" else "DEGRADED",
            "last_cycle_duration_seconds": cycle_stats.get("duration_seconds", 0),
            "stories_harvested": cycle_stats.get("harvested", 0),
            "stories_refined": cycle_stats.get("refined", 0),
            "vault_inserted": cycle_stats.get("vault_inserted", 0),
            "dispatches_routed": cycle_stats.get("dispatches_routed", 0),
            "subscribers_paged": cycle_stats.get("subscribers_paged", 0),
            "duplicates_prevented": cycle_stats.get("duplicates_prevented", 0),
            "error": cycle_stats.get("error", ""),
            "by_channel": cycle_stats.get("by_channel", {}),
            "source_distribution": cycle_stats.get("source_distribution", {})
        }
        atomic_write_json(HEALTH_FILE, telemetry)
    except Exception as e:
        print(f"[Telemetry Notice] Could not update health file: {e}")


def run_autonomous_cycle(
    genre: str = "ALL",
    min_score: int = 50,
    max_per_channel: int = 3,
    dry_run: bool = False
) -> Dict[str, Any]:
    """
    Executes a complete, end-to-end autonomous ingestion, refinement,
    vault indexing, and tailored channel dispatch cycle.
    """
    lock_fh = acquire_process_lock("autonomous_cycle", lock_dir=DATA_DIR, nonblocking=True)
    if lock_fh is None:
        print("[AUTONOMOUS CYCLE] Another autonomous cycle already holds the lock; skipping duplicate run.")
        return {"status": "SKIPPED", "reason": "Another autonomous cycle is already running"}

    start_time = time.time()
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    print(f"\n{'='*65}")
    print(f"[AUTONOMOUS CYCLE] Commencing Intelligence Pipeline: {now_str}")
    print(f"Target Genre: [{genre.upper()}] | Min Signal Score: {min_score} | Dry-Run: {dry_run}")
    print(f"{'='*65}")

    stats = {
        "status": "IN_PROGRESS",
        "started_at": now_str,
        "harvested": 0,
        "refined": 0,
        "vault_inserted": 0,
        "dispatches_routed": 0,
        "subscribers_paged": 0,
        "duplicates_prevented": 0,
        "by_channel": {},
        "duration_seconds": 0
    }

    try:
        # Step 1: Multi-Tier Source Ingestion
        print("\n[Phase 1/5] Ingesting multi-domain sources (RSS, APIs, HN, HF, arXiv)...")
        raw_stories = collect_all_sources(genre)
        stats["harvested"] = len(raw_stories)
        if not raw_stories:
            print("[Autonomous Pipeline] No raw stories harvested this cycle.")
            stats["status"] = "DEGRADED"
            stats["error"] = "zero stories harvested from all sources"
            stats["duration_seconds"] = round(time.time() - start_time, 2)
            notify_admin_failure("Zero stories harvested across all feed/API collectors.")
            update_health_telemetry(stats)
            return stats

        # Step 2: Semantic Clustering & Virality Analysis
        print(f"\n[Phase 2/5] Running semantic clustering & 5-pillar fact refinement on {len(raw_stories)} stories...")
        enriched = cluster_and_enrich_stories(raw_stories)
        refined = batch_refine_high_signal_stories(enriched)
        stats["refined"] = len(refined)

        # Step 3: Chronological Story Arc Linking
        print("\n[Phase 3/5] Linking chronological story arcs & predecessor context...")
        processed_stories = link_chronological_story_arcs(refined)

        if not dry_run:
            try:
                from ai_analyst import enrich_top_stories_with_ai
                enrich_top_stories_with_ai(processed_stories, top_n=8)
            except Exception as ai_err:
                print(f"    [AI Analyst Notice] {ai_err}")

        # Step 4: Permanent Vault Storage
        print("\n[Phase 4/5] Preserving intelligence into SQLite Tech Vault...")
        vault_res = save_stories_to_vault(processed_stories)
        stats["vault_inserted"] = vault_res.get("inserted", 0)
        print(f"    [Vault] Indexed {vault_res.get('inserted', 0)} new stories, updated {vault_res.get('updated', 0)} (Total: {vault_res.get('total', 0)})")
        try:
            from alpha_tracker import track_story_lead_times
            lt_res = track_story_lead_times(lookback_hours=168)
            if lt_res.get("new_matches", 0) > 0:
                print(f"    [Lead-Time] Logged {lt_res['new_matches']} new early-vs-mainstream speed comparisons.")
        except Exception as lt_err:
            print(f"    [Lead-Time Notice] {lt_err}")

        # Step 5: Multi-Channel Telegram Dispatch & Pager Delivery
        print("\n[Phase 5/5] Executing tailored channel dispatch & Bespoke Signal Pagers...")
        if dry_run:
            print("    [Dry-Run Active] Skipping network dispatch calls.")
            stats["dispatches_routed"] = 0
            stats["duplicates_prevented"] = 0
        else:
            pro_stats = dispatch_high_signal_stories(
                processed_stories,
                min_score=min_score,
                max_per_channel=max_per_channel
            )
            stats["dispatches_routed"] = pro_stats.get("routed", 0)
            stats["duplicates_prevented"] = pro_stats.get("skipped_duplicate", 0)
            stats["subscribers_paged"] = pro_stats.get("paged_subscribers", 0)
            stats["by_channel"] = pro_stats.get("by_channel", {})
            print(f"    [Dispatch] {pro_stats.get('routed', 0)} stories routed, {pro_stats.get('skipped_duplicate', 0)} duplicates prevented, {pro_stats.get('paged_subscribers', 0)} subscribers paged.")

            # Immediate Breaking News push to Public Channel (@extrovertnerd)
            try:
                from public_channel_engine import dispatch_public_breaking_news
                pub_breaking = dispatch_public_breaking_news(processed_stories, min_score=88, max_posts=2, dry_run=False)
                stats["public_breaking_posted"] = pub_breaking
                if pub_breaking:
                    print(f"    [Public Breaking] Pushed {pub_breaking} breaking news alert(s) to public channel.")
            except Exception as pb_err:
                print(f"    [Public Breaking Notice] {pb_err}")

        # Step 6: Multi-Platform Syndication (Twitter Threads, LinkedIn Carousel, Newsletter)
        try:
            from syndication_engine import run_multi_platform_syndication
            print("\n[Phase 6/7] Executing multi-platform syndication (Twitter, LinkedIn, Newsletter)...")
            synd_res = run_multi_platform_syndication(processed_stories[:10])
            stats["syndication"] = synd_res.get("status", "SUCCESS")
        except Exception as s_err:
            print(f"    [Syndication Notice] {s_err}")

        # Step 7: Scheduled Daily Intelligence Editions (08:30, 13:30, 19:30, 22:30 IST)
        try:
            print("\n[Phase 7/7] Checking 4x daily scheduled edition windows...")
            editions_dispatched = check_and_dispatch_scheduled_editions(dry_run=dry_run)
            stats["scheduled_editions"] = editions_dispatched
            if editions_dispatched:
                print(f"    [Scheduled Editions] Successfully dispatched: {', '.join(editions_dispatched)}")
            else:
                print("    [Scheduled Editions] No pending scheduled editions for this cycle window.")
        except Exception as e_err:
            print(f"    [Scheduled Editions Notice] {e_err}")
            notify_admin_failure(f"Scheduled editions check failed: {e_err}")

        # Run Churn & Subscription Lifecycle Check
        try:
            churn_res = run_churn_cycle()
            print(f"    [Subscription Manager] Processed {churn_res.get('processed', 0)} subscriber lifecycle checks.")
        except Exception as c_err:
            print(f"    [Subscription Manager Notice] {c_err}")

        alpha_res = run_alpha_tracking_step(enriched)
        stats["alpha_flagged"] = alpha_res["flagged"]
        stats["alpha_confirmed"] = alpha_res["confirmed"]

        src_dist: Dict[str, int] = {}
        for s in raw_stories:
            src_name = str(s.get("source", "unknown")).strip() or "unknown"
            src_dist[src_name] = src_dist.get(src_name, 0) + 1
        stats["source_distribution"] = src_dist

        if not dry_run:
            try:
                from webhook_engine import dispatch_webhooks_for_stories
                wh_res = dispatch_webhooks_for_stories(processed_stories)
                stats["webhooks_delivered"] = wh_res.get("delivered", 0)
            except Exception as w_err:
                print(f"    [Webhook Notice] {w_err}")
                notify_admin_failure(f"Webhook dispatch error: {w_err}")

            try:
                pruned = prune_old_media_assets(days=10)
                stats["media_pruned"] = pruned.get("files_deleted", 0)
                if pruned.get("files_deleted", 0) > 0:
                    print(f"    [Storage Hygiene] Removed {pruned['files_deleted']} image/export files older than 10 days (stories preserved in vault).")
            except Exception as p_err:
                print(f"    [Storage Hygiene Notice] {p_err}")

        stats["status"] = "SUCCESS"
        stats["duration_seconds"] = round(time.time() - start_time, 2)
        print(f"\n[OK] Autonomous cycle concluded in {stats['duration_seconds']}s.")

    except Exception as e:
        stats["status"] = "FAILED"
        stats["error"] = str(e)
        stats["duration_seconds"] = round(time.time() - start_time, 2)
        print(f"\n[ERROR] Pipeline exception encountered: {e}")
        notify_admin_failure(str(e))

    update_health_telemetry(stats)
    if not dry_run and stats.get("status") == "SUCCESS":
        try:
            from hf_vault_sync import backup_vault_to_hf
            bk_res = backup_vault_to_hf()
            if bk_res.get("status") == "error":
                notify_admin_failure(f"HF backup error: {bk_res.get('errors')}")
        except Exception as hf_err:
            print(f"    [HF Sync Notice] {hf_err}")
            notify_admin_failure(f"HF backup exception: {hf_err}")
    try:
        from ripple_engine import invalidate_intel_cache, warm_all_intel_caches
        invalidate_intel_cache()
        if not dry_run:
            warm_all_intel_caches()
    except Exception:
        pass
    release_process_lock(lock_fh)
    import gc
    gc.collect()
    return stats


class AutonomousDaemon:
    """
    Continuous 24/7 self-healing scheduler daemon for the ExtrovertNerd intelligence engine.
    """
    def __init__(
        self,
        interval_minutes: int = 60,
        genre: str = "ALL",
        min_score: int = 50,
        max_per_channel: int = 3
    ):
        self.interval_minutes = interval_minutes
        self.genre = genre
        self.min_score = min_score
        self.max_per_channel = max_per_channel
        self.running = False
        self.cycle_count = 0

        # Only register OS signals if running on the main interpreter thread
        try:
            if threading.current_thread() is threading.main_thread():
                signal.signal(signal.SIGINT, self._shutdown)
                signal.signal(signal.SIGTERM, self._shutdown)
        except Exception:
            pass

    def _shutdown(self, signum, frame):
        sig_name = signal.Signals(signum).name
        print(f"\n[Autonomous Daemon] Received shutdown signal {sig_name}. Finishing cleanly...")
        self.running = False

    def start(self, run_immediately: bool = True):
        self.running = True
        print(f"\n{'='*65}")
        print(f"[EXTROVERTNERD 24/7 AUTONOMOUS INTELLIGENCE DAEMON INITIALIZED]")
        print(f"Interval: Every {self.interval_minutes} minutes | Target Genre: [{self.genre}]")
        print(f"Signal Floor: {self.min_score} | Max Per Channel: {self.max_per_channel}")
        print(f"{'='*65}\n")

        try:
            if run_immediately and self.running:
                print("[Daemon] Triggering immediate cycle #1...")
                self.cycle_count += 1
                run_autonomous_cycle(
                    genre=self.genre,
                    min_score=self.min_score,
                    max_per_channel=self.max_per_channel
                )

            while self.running:
                sleep_sec = self.interval_minutes * 60
                next_run = datetime.now(timezone.utc) + timedelta(seconds=sleep_sec)
                print(f"\n[Daemon Standby] Next cycle scheduled for {next_run.strftime('%Y-%m-%d %H:%M:%S UTC')} (in {self.interval_minutes}m)...")

                # Responsive sleep in 5-second increments; check scheduled editions every 30s
                wake_target = time.time() + sleep_sec
                last_edition_check = 0.0
                while self.running and time.time() < wake_target:
                    if time.time() - last_edition_check >= 30.0:
                        try:
                            sent_ed = check_and_dispatch_scheduled_editions(dry_run=False)
                            if sent_ed:
                                try:
                                    from hf_vault_sync import backup_vault_to_hf
                                    backup_vault_to_hf()
                                except Exception:
                                    pass
                        except Exception as ed_err:
                            print(f"[Standby Edition Notice] {ed_err}")
                        last_edition_check = time.time()
                    time.sleep(min(5.0, max(0.5, wake_target - time.time())))

                if self.running:
                    self.cycle_count += 1
                    print(f"\n[Daemon Cycle #{self.cycle_count}] Starting scheduled intelligence run...")
                    run_autonomous_cycle(
                        genre=self.genre,
                        min_score=self.min_score,
                        max_per_channel=self.max_per_channel
                    )
        finally:
            try:
                from hf_vault_sync import backup_vault_to_hf
                backup_vault_to_hf()
            except Exception:
                pass


def main():
    parser = argparse.ArgumentParser(description="ExtrovertNerd Autonomous 24/7 Pipeline Engine")
    parser.add_argument("--once", action="store_true", help="Execute single autonomous cycle and exit")
    parser.add_argument("--interval", type=int, default=60, help="Daemon interval in minutes (default: 60)")
    parser.add_argument("--genre", type=str, default="ALL", help="Target category genre (default: ALL)")
    parser.add_argument("--min-score", type=int, default=50, help="Minimum signal score threshold (default: 50)")
    parser.add_argument("--max-per-channel", type=int, default=3, help="Maximum dispatches per channel per cycle (default: 3)")
    parser.add_argument("--dry-run", action="store_true", help="Run pipeline without transmitting live Telegram alerts")
    parser.add_argument("--no-initial", action="store_true", help="Do not run initial cycle on daemon startup")
    parser.add_argument("--dispatch-edition", action="store_true", help="Immediately dispatch the scheduled daily intelligence edition")
    parser.add_argument("--slot", type=str, default=None, choices=["MORNING_PULSE", "MIDDAY_PULSE", "EVENING_DIGEST", "NIGHTLY_TOP10"], help="Specific edition slot to dispatch")
    parser.add_argument("--force", action="store_true", help="Force edition dispatch even if already logged today")

    args = parser.parse_args()

    if args.dispatch_edition:
        from morning_pulse_engine import dispatch_scheduled_edition
        print(f"[*] Manual execution: Triggering scheduled edition (slot: {args.slot or 'AUTO'}, force: {args.force})...")
        res = dispatch_scheduled_edition(slot_code=args.slot, force=args.force)
        print(f"[Result] Scheduled edition dispatch status: {res}")
        sys.exit(0 if res.get("success") else 1)
    elif args.once:
        res = run_autonomous_cycle(
            genre=args.genre,
            min_score=args.min_score,
            max_per_channel=args.max_per_channel,
            dry_run=args.dry_run
        )
        sys.exit(0 if res.get("status") == "SUCCESS" else 1)
    else:
        daemon = AutonomousDaemon(
            interval_minutes=args.interval,
            genre=args.genre,
            min_score=args.min_score,
            max_per_channel=args.max_per_channel
        )
        daemon.start(run_immediately=not args.no_initial)


if __name__ == "__main__":
    main()

# Backward-compatibility alias
AutonomousIntelligenceDaemon = AutonomousDaemon
