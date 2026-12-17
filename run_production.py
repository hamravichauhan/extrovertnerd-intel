#!/usr/bin/env python3
"""
ExtrovertNerd Unified 24/7 Production Process Supervisor
Manages:
1. Web SaaS Portal & REST API (uvicorn api:app)
2. Telegram Bot Service (bot_service.py)
3. Autonomous 24/7 Ingestion & Dispatch Engine (autonomous_engine.py --interval 60)

Automatically restarts crashed workers with backoff and handles SIGINT/SIGTERM gracefully.
STRICT DESIGN: Zero emojis, 100% ExtrovertNerd branded.
"""

import os
import sys
import time
import signal
import subprocess
from typing import Dict, List, Any

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

SERVICES: List[Dict[str, Any]] = [
    {
        "name": "web_api",
        "cmd": [
            sys.executable, "-m", "uvicorn", "api:app",
            "--host", "0.0.0.0",
            "--port", os.getenv("PORT", "7860")
        ],
        # Prevent FastAPI lifespan from spawning duplicate bot/daemon threads
        "env": {
            "ENABLE_BOT_SERVICE": "false",
            "ENABLE_AUTONOMOUS_DAEMON": "false",
        },
    },
    {
        "name": "telegram_bot",
        "cmd": [sys.executable, os.path.join(BASE_DIR, "bot_service.py")],
    },
    {
        "name": "autonomous_engine",
        "cmd": [
            sys.executable, os.path.join(BASE_DIR, "autonomous_engine.py"),
            "--interval", os.getenv("AUTONOMOUS_INTERVAL", "60")
        ],
    },
]


def start_process(service: Dict[str, Any]) -> subprocess.Popen:
    print(f"[SUPERVISOR] Starting service '{service['name']}': {' '.join(service['cmd'])}")
    env = os.environ.copy()
    if service.get("env"):
        env.update(service["env"])
    return subprocess.Popen(service["cmd"], cwd=BASE_DIR, env=env)


def supervise_all(poll_interval: float = 3.0) -> None:
    try:
        from hf_vault_sync import restore_vault_from_hf
        restore_vault_from_hf()
    except Exception as hf_err:
        print(f"[SUPERVISOR] HF vault restore notice: {hf_err}")

    running: Dict[str, subprocess.Popen] = {}
    stop_requested = False

    def _handle_signal(signum, _frame):
        nonlocal stop_requested
        print(f"[SUPERVISOR] Received signal {signum}. Shutting down all services...")
        stop_requested = True

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    for svc in SERVICES:
        running[svc["name"]] = start_process(svc)

    try:
        while not stop_requested:
            for svc in SERVICES:
                name = svc["name"]
                proc = running[name]
                ret = proc.poll()
                if ret is not None and not stop_requested:
                    print(f"[WARN] Service '{name}' exited with code {ret}. Restarting in 5s...")
                    time.sleep(5)
                    if not stop_requested:
                        running[name] = start_process(svc)
            time.sleep(poll_interval)
    finally:
        for name, proc in running.items():
            if proc.poll() is None:
                print(f"[SUPERVISOR] Terminating '{name}' (PID {proc.pid})...")
                proc.terminate()
        for name, proc in running.items():
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                print(f"[SUPERVISOR] Force killing '{name}' (PID {proc.pid})...")
                proc.kill()
        try:
            from hf_vault_sync import backup_vault_to_hf
            backup_vault_to_hf()
        except Exception as bk_err:
            print(f"[SUPERVISOR] Final HF backup notice: {bk_err}")
        print("[OK] All ExtrovertNerd production services stopped cleanly.")


if __name__ == "__main__":
    supervise_all()
