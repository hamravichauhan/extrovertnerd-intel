#!/usr/bin/env python3
"""
Standalone migration script for News_gen_new/data/api_keys.json:
1. Creates a permission-restricted (0600) timestamped backup before modifying anything.
2. Converts plaintext API keys to SHA-256 hashed v2 records.
3. Strips legacy hardcoded starter keys (agy_free_dev_001, agy_pro_live_778, agy_ent_vip_990, agy_admin_master_secret).

Usage:
    python scripts/migrate_api_keys.py --dry-run
    python scripts/migrate_api_keys.py
    python scripts/migrate_api_keys.py --file /path/to/api_keys.json
"""

import argparse
import json
import os
import shutil
import sys
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)


def migrate_file(keys_file: str, dry_run: bool = False, backup: bool = True) -> dict:
    from auth_manager import migrate_key_store_dict

    if not os.path.exists(keys_file):
        return {"status": "missing_file", "keys_file": keys_file}

    with open(keys_file, "r", encoding="utf-8") as f:
        raw_data = json.load(f)

    store, summary = migrate_key_store_dict(raw_data)
    summary["keys_file"] = keys_file
    summary["dry_run"] = dry_run

    if dry_run:
        summary["status"] = "dry_run"
        return summary

    if backup:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        bak_path = f"{keys_file}.pre_hash_{stamp}.bak"
        shutil.copy2(keys_file, bak_path)
        try:
            os.chmod(bak_path, 0o600)
        except OSError:
            pass
        summary["backup_path"] = bak_path

    tmp_path = f"{keys_file}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(store, f, indent=2)
    os.replace(tmp_path, keys_file)
    try:
        os.chmod(keys_file, 0o600)
    except OSError:
        pass
    summary["status"] = "migrated"
    return summary


def main() -> int:
    from auth_manager import KEYS_FILE

    parser = argparse.ArgumentParser(description="Migrate plaintext api_keys.json to SHA-256 hashed v2 store.")
    parser.add_argument("--file", default=KEYS_FILE, help="Path to api_keys.json")
    parser.add_argument("--dry-run", action="store_true", help="Inspect without writing")
    parser.add_argument("--no-backup", action="store_true", help="Skip creating .bak copy")
    args = parser.parse_args()

    res = migrate_file(args.file, dry_run=args.dry_run, backup=not args.no_backup)
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
