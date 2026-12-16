"""
Lightweight Hugging Face Dataset synchronization for persistent SQLite vault
storage across ephemeral container restarts (Docker Spaces / Render).
No-ops cleanly when HF_TOKEN or HF_DATASET_REPO is not configured.
"""

import os
import shutil
import sqlite3
import tempfile
from typing import Dict, Any

from config import DATA_DIR

SYNC_FILES = ("tech_vault.db", "health_status.json", "posted_history.json", "api_keys.json", ".vault_key")


def _get_hf_config():
    token = (os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACE_TOKEN") or "").strip()
    repo_id = (os.getenv("HF_DATASET_REPO") or "").strip()
    return token, repo_id


def _is_valid_sqlite(path: str) -> bool:
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return False
    try:
        conn = sqlite3.connect(path, timeout=5.0)
        res = conn.execute("PRAGMA quick_check;").fetchone()
        conn.close()
        return bool(res and res[0] == "ok")
    except Exception:
        return False


def restore_vault_from_hf() -> Dict[str, Any]:
    """Downloads persisted vault files from a private HF Dataset on startup."""
    token, repo_id = _get_hf_config()
    if not token or not repo_id:
        return {"status": "skipped", "reason": "HF_TOKEN or HF_DATASET_REPO not set"}

    try:
        from huggingface_hub import hf_hub_download
    except ImportError:
        return {"status": "skipped", "reason": "huggingface_hub not installed"}

    os.makedirs(DATA_DIR, exist_ok=True)
    restored = []
    for fname in SYNC_FILES:
        try:
            downloaded = hf_hub_download(
                repo_id=repo_id,
                filename=fname,
                repo_type="dataset",
                token=token,
                local_dir=tempfile.mkdtemp(prefix="hf_restore_"),
            )
            dest = os.path.join(DATA_DIR, fname)
            if fname == "tech_vault.db" and not _is_valid_sqlite(downloaded):
                print(f"[HF SYNC] Skipping invalid remote SQLite snapshot for {fname}")
                continue
            if fname == "tech_vault.db":
                for sidecar in (f"{dest}-wal", f"{dest}-shm", f"{dest}-journal"):
                    if os.path.exists(sidecar):
                        try:
                            os.remove(sidecar)
                        except OSError:
                            pass
            shutil.copy2(downloaded, dest)
            if fname in ("api_keys.json", ".vault_key"):
                try:
                    os.chmod(dest, 0o600)
                except OSError:
                    pass
            restored.append(fname)
        except Exception as err:
            print(f"[HF SYNC] Restore notice for {fname}: {err}")

    if restored:
        print(f"[HF SYNC] Restored from {repo_id}: {', '.join(restored)}")
    return {"status": "ok", "restored": restored}


def backup_vault_to_hf() -> Dict[str, Any]:
    """Creates an online SQLite backup snapshot and uploads vault files to HF Dataset."""
    token, repo_id = _get_hf_config()
    if not token or not repo_id:
        return {"status": "skipped", "reason": "HF_TOKEN or HF_DATASET_REPO not set"}

    try:
        from huggingface_hub import HfApi
    except ImportError:
        return {"status": "skipped", "reason": "huggingface_hub not installed"}

    api = HfApi(token=token)
    try:
        api.create_repo(repo_id=repo_id, repo_type="dataset", private=True, exist_ok=True)
    except Exception as repo_err:
        print(f"[HF SYNC] Repo check notice: {repo_err}")

    uploaded = []
    with tempfile.TemporaryDirectory(prefix="hf_backup_") as tmpdir:
        db_src = os.path.join(DATA_DIR, "tech_vault.db")
        if os.path.exists(db_src):
            db_snap = os.path.join(tmpdir, "tech_vault.db")
            try:
                src_conn = sqlite3.connect(db_src, timeout=15.0)
                dst_conn = sqlite3.connect(db_snap)
                src_conn.backup(dst_conn)
                dst_conn.close()
                src_conn.close()
                api.upload_file(
                    path_or_fileobj=db_snap,
                    path_in_repo="tech_vault.db",
                    repo_id=repo_id,
                    repo_type="dataset",
                    commit_message="chore(vault): sync tech_vault.db snapshot",
                )
                uploaded.append("tech_vault.db")
            except Exception as db_err:
                print(f"[HF SYNC] DB backup error: {db_err}")

        for fname in ("health_status.json", "posted_history.json", "api_keys.json", ".vault_key"):
            fpath = os.path.join(DATA_DIR, fname)
            if os.path.exists(fpath):
                try:
                    api.upload_file(
                        path_or_fileobj=fpath,
                        path_in_repo=fname,
                        repo_id=repo_id,
                        repo_type="dataset",
                        commit_message=f"chore(vault): sync {fname}",
                    )
                    uploaded.append(fname)
                except Exception as f_err:
                    print(f"[HF SYNC] Upload notice for {fname}: {f_err}")

    if uploaded:
        print(f"[HF SYNC] Backed up to {repo_id}: {', '.join(uploaded)}")
    return {"status": "ok", "uploaded": uploaded}
