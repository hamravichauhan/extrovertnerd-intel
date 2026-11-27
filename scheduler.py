#!/usr/bin/env python3
"""
24/7 Autonomous News & Intelligence Daemon Scheduler
Runs the ingestion, refinement, visual rendering, and multi-channel dispatch pipeline on a schedule.
Supports cron-style daily targets (e.g., 02:00, 08:00, 14:00, 20:00 UTC) or fixed interval looping.
"""

import os
import sys
import time
import signal
import argparse
import subprocess
from datetime import datetime, timezone, timedelta
from typing import List, Optional

from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

from config import DATA_DIR

DEFAULT_UTC_SCHEDULE = ["03:00", "08:00", "14:00", "17:00"]


class AutonomousScheduler:
    def __init__(
        self,
        schedule_times: Optional[List[str]] = None,
        interval_hours: Optional[float] = None,
        use_utc: bool = True,
        target_genre: str = "ALL"
    ):
        self.schedule_times = sorted(schedule_times or DEFAULT_UTC_SCHEDULE)
        self.interval_hours = interval_hours
        self.use_utc = use_utc
        self.target_genre = target_genre
        self.running = False
        self.current_process: Optional[subprocess.Popen] = None
        self.stats = {
            "start_time": datetime.now(timezone.utc).isoformat(),
            "total_cycles": 0,
            "success_cycles": 0,
            "failed_cycles": 0,
            "last_run": None,
            "next_run": None
        }

        # Setup graceful signal handlers
        signal.signal(signal.SIGINT, self._handle_shutdown)
        signal.signal(signal.SIGTERM, self._handle_shutdown)

    def _handle_shutdown(self, signum, frame):
        sig_name = signal.Signals(signum).name
        print(f"\n[Scheduler] Caught signal {sig_name}. Gracefully terminating daemon...")
        self.running = False
        if self.current_process and self.current_process.poll() is None:
            print("[Scheduler] Waiting up to 15s for active pipeline cycle to cleanly conclude...")
            try:
                self.current_process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                print("[Scheduler] Active process timed out, terminating child...")
                self.current_process.terminate()
        sys.exit(0)

    def get_current_time(self) -> datetime:
        return datetime.now(timezone.utc) if self.use_utc else datetime.now()

    def calculate_next_run(self) -> datetime:
        now = self.get_current_time()

        if self.interval_hours:
            return now + timedelta(hours=self.interval_hours)

        # Parse daily schedule times (HH:MM)
        candidates = []
        for t_str in self.schedule_times:
            parts = [int(p) for p in t_str.split(":")]
            target_hour = parts[0]
            target_min = parts[1] if len(parts) > 1 else 0

            candidate = now.replace(hour=target_hour, minute=target_min, second=0, microsecond=0)
            if candidate <= now:
                # Target for this time today already passed, schedule for tomorrow
                candidate += timedelta(days=1)
            candidates.append(candidate)

        return min(candidates)

    def execute_pipeline(self) -> bool:
        """Launches the complete pipeline in an isolated sub-process."""
        now_str = self.get_current_time().strftime("%Y-%m-%d %H:%M:%S %Z")
        print(f"\n{'='*65}")
        print(f" [DAEMON CYCLE #{self.stats['total_cycles'] + 1}] Launching Pipeline: {now_str}")
        print(f" Target Genre: [{self.target_genre}] | Engine: Subprocess Isolated")
        print(f"{'='*65}")

        self.stats["total_cycles"] += 1
        self.stats["last_run"] = self.get_current_time().isoformat()

        engine_script = "autonomous_engine.py" if os.path.exists(os.path.join(BASE_DIR, "autonomous_engine.py")) else "pipeline.py"
        cmd = [sys.executable, os.path.join(BASE_DIR, engine_script), "--once"]
        if self.target_genre and self.target_genre != "ALL":
            cmd.extend(["--genre", self.target_genre])

        t0 = time.time()
        try:
            self.current_process = subprocess.Popen(
                cmd,
                cwd=BASE_DIR,
                stdout=sys.stdout,
                stderr=sys.stderr
            )
            ret_code = self.current_process.wait()
            self.current_process = None
            elapsed_sec = round(time.time() - t0, 1)

            if ret_code == 0:
                print(f"\n[OK] [Scheduler] Cycle #{self.stats['total_cycles']} Completed Successfully ({elapsed_sec}s)")
                self.stats["success_cycles"] += 1
                return True
            else:
                print(f"\n[ERROR] [Scheduler] Cycle #{self.stats['total_cycles']} Exited with Error Code: {ret_code} ({elapsed_sec}s)")
                self.stats["failed_cycles"] += 1
                return False

        except Exception as e:
            print(f"\n[ERROR] [Scheduler] Pipeline Execution Exception: {e}")
            self.stats["failed_cycles"] += 1
            return False

    def run_daemon(self, run_now: bool = False):
        self.running = True
        tz_label = "UTC" if self.use_utc else "LOCAL"
        print(f"\n{'='*65}")
        print(f" AUTONOMOUS NEWS & INTELLIGENCE SCHEDULER INITIALIZED")
        print(f"{'='*65}")
        print(f" Mode:           24/7 Persistent Daemon")
        print(f" Timezone:       {tz_label}")
        if self.interval_hours:
            print(f" Interval:       Every {self.interval_hours} hours")
        else:
            print(f" Schedule Times: {', '.join(self.schedule_times)} {tz_label}")
        print(f" Target Genre:   [{self.target_genre}]")
        print(f"{'='*65}\n")

        if run_now:
            print("[*] Immediate initial startup trigger (--run-now active)...")
            self.execute_pipeline()

        while self.running:
            next_run = self.calculate_next_run()
            self.stats["next_run"] = next_run.isoformat()
            now = self.get_current_time()
            sleep_seconds = max(1.0, (next_run - now).total_seconds())

            hours_left = int(sleep_seconds // 3600)
            mins_left = int((sleep_seconds % 3600) // 60)
            secs_left = int(sleep_seconds % 60)

            print(
                f"[Scheduler Standby] Next cycle at {next_run.strftime('%Y-%m-%d %H:%M:%S')} {tz_label} "
                f"(in {hours_left}h {mins_left}m {secs_left}s) | "
                f"Stats: {self.stats['success_cycles']} Passed, {self.stats['failed_cycles']} Failed"
            )

            # Sleep in small 5-second intervals to allow responsive SIGINT signal catching
            wake_target = time.time() + sleep_seconds
            while self.running and time.time() < wake_target:
                time.sleep(min(5.0, max(0.5, wake_target - time.time())))

            if self.running:
                self.execute_pipeline()


def main():
    parser = argparse.ArgumentParser(description="24/7 Autonomous News & Intelligence Daemon")
    parser.add_argument("--times", type=str, default=None,
                        help="Comma-separated run times in HH:MM (e.g. '02:00,08:00,14:00,20:00')")
    parser.add_argument("--interval", type=float, default=None,
                        help="Run interval in hours (e.g. 6.0 for every 6 hours)")
    parser.add_argument("--run-now", action="store_true",
                        help="Execute an initial pipeline run immediately on startup")
    parser.add_argument("--once", action="store_true",
                        help="Execute a single pipeline cycle and exit")
    parser.add_argument("--genre", type=str, default="ALL",
                        help="Target category genre to curate (ALL, AI_TECH, DEV_SECURITY, etc.)")
    parser.add_argument("--local-tz", action="store_true",
                        help="Use local machine timezone instead of default UTC")

    args = parser.parse_args()

    schedule_times = [t.strip() for t in args.times.split(",")] if args.times else None

    scheduler = AutonomousScheduler(
        schedule_times=schedule_times,
        interval_hours=args.interval,
        use_utc=not args.local_tz,
        target_genre=args.genre
    )

    if args.once:
        success = scheduler.execute_pipeline()
        sys.exit(0 if success else 1)
    else:
        scheduler.run_daemon(run_now=args.run_now)


if __name__ == "__main__":
    main()
