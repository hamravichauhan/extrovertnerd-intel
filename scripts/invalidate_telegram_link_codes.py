#!/usr/bin/env python3
"""
Standalone migration script to invalidate all existing Telegram link codes.
Marks all rows in telegram_link_codes as used/expired without deleting account data.

Usage:
    python scripts/invalidate_telegram_link_codes.py --dry-run
    python scripts/invalidate_telegram_link_codes.py
    python scripts/invalidate_telegram_link_codes.py --db /path/to/tech_vault.db
"""

import argparse
import os
import sqlite3
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)


def invalidate_all_link_codes(db_path: str, dry_run: bool = False) -> dict:
    if not os.path.exists(db_path):
        return {"status": "missing_db", "db_path": db_path, "active_before": 0, "invalidated": 0}

    conn = sqlite3.connect(db_path, timeout=15.0)
    cur = conn.cursor()
    has_table = cur.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='telegram_link_codes'"
    ).fetchone()
    if not has_table:
        conn.close()
        return {"status": "no_table", "db_path": db_path, "active_before": 0, "invalidated": 0}

    total_rows = int(cur.execute("SELECT COUNT(*) FROM telegram_link_codes").fetchone()[0])
    active_before = int(
        cur.execute("SELECT COUNT(*) FROM telegram_link_codes WHERE COALESCE(used, 0) = 0").fetchone()[0]
    )

    invalidated = 0
    if not dry_run:
        res = cur.execute(
            "UPDATE telegram_link_codes SET used = 1, expires_at = 0 WHERE COALESCE(used, 0) = 0 OR expires_at > 0"
        )
        invalidated = int(res.rowcount or 0)
        has_attempts = cur.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='telegram_link_attempts'"
        ).fetchone()
        if has_attempts:
            cur.execute("DELETE FROM telegram_link_attempts")
        conn.commit()
    conn.close()
    return {
        "status": "dry_run" if dry_run else "invalidated",
        "db_path": db_path,
        "total_rows": total_rows,
        "active_before": active_before,
        "invalidated": invalidated,
    }


def main() -> int:
    from vault import DB_PATH

    parser = argparse.ArgumentParser(description="Invalidate all existing Telegram email-sync link codes.")
    parser.add_argument("--db", default=DB_PATH, help="Path to tech_vault.db")
    parser.add_argument("--dry-run", action="store_true", help="Inspect counts without modifying the database")
    args = parser.parse_args()

    result = invalidate_all_link_codes(args.db, dry_run=args.dry_run)
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
