"""
Lightweight Hugging Face Dataset synchronization for persistent SQLite vault
storage across ephemeral container restarts (Docker Spaces / Render).
- Validates PRAGMA integrity_check before upload and on restore
- Protects populated remote snapshots against empty-DB overwrites
- Maintains rolling backups (tech_vault.db, tech_vault_prev.db, tech_vault_weekly.db)
- Atomically stages and swaps restored files via os.replace after clearing WAL sidecars
No-ops cleanly when HF_TOKEN or HF_DATASET_REPO is not configured.
"""

import os
import time
import shutil
import sqlite3
import tempfile
from typing import Dict, Any, List, Optional, Tuple

from config import DATA_DIR

SYNC_FILES = ("tech_vault.db", "health_status.json", "posted_history.json", "api_keys.json", ".vault_key")
DB_BACKUP_CANDIDATES = ("tech_vault.db", "tech_vault_prev.db", "tech_vault_weekly.db")


def _get_hf_config():
    token = (os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACE_TOKEN") or "").strip()
    repo_id = (os.getenv("HF_DATASET_REPO") or "").strip()
    return token, repo_id


def _is_valid_sqlite(path: str) -> bool:
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return False
    conn = None
    try:
        conn = sqlite3.connect(path, timeout=5.0)
        res = conn.execute("PRAGMA integrity_check;").fetchone()
        return bool(res and str(res[0]).lower() == "ok")
    except Exception:
        return False
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _vault_row_counts(path: str) -> Dict[str, Any]:
    counts: Dict[str, Any] = {"has_stories_table": False, "stories": 0, "subscribers": 0}
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return counts
    conn = None
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5.0)
        tables = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "stories" in tables:
            counts["has_stories_table"] = True
            counts["stories"] = int(conn.execute("SELECT COUNT(*) FROM stories").fetchone()[0] or 0)
        if "subscribers" in tables:
            counts["subscribers"] = int(conn.execute("SELECT COUNT(*) FROM subscribers").fetchone()[0] or 0)
    except Exception:
        pass
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
    return counts


def _atomic_replace_file(
    src_path: str,
    dest_path: str,
    *,
    remove_sqlite_sidecars: bool = False,
    chmod_mode: Optional[int] = None,
) -> None:
    dest_dir = os.path.dirname(dest_path) or DATA_DIR
    os.makedirs(dest_dir, exist_ok=True)
    fd, stage_path = tempfile.mkstemp(prefix=f".{os.path.basename(dest_path)}.tmp_", dir=dest_dir)
    try:
        with os.fdopen(fd, "wb") as dst_f, open(src_path, "rb") as src_f:
            shutil.copyfileobj(src_f, dst_f)
            dst_f.flush()
            try:
                os.fsync(dst_f.fileno())
            except OSError:
                pass
        if remove_sqlite_sidecars:
            for sidecar in (f"{dest_path}-wal", f"{dest_path}-shm", f"{dest_path}-journal"):
                if os.path.exists(sidecar):
                    try:
                        os.remove(sidecar)
                    except OSError:
                        pass
        os.replace(stage_path, dest_path)
        if chmod_mode is not None:
            try:
                os.chmod(dest_path, chmod_mode)
            except OSError:
                pass
    finally:
        if os.path.exists(stage_path):
            try:
                os.remove(stage_path)
            except OSError:
                pass


def restore_vault_from_hf(only_if_missing: bool = False) -> Dict[str, Any]:
    """Downloads persisted vault files from a private HF Dataset on startup."""
    token, repo_id = _get_hf_config()
    if not token or not repo_id:
        return {"status": "skipped", "reason": "HF_TOKEN or HF_DATASET_REPO not set"}

    try:
        from huggingface_hub import hf_hub_download
    except ImportError:
        return {"status": "skipped", "reason": "huggingface_hub not installed"}

    os.makedirs(DATA_DIR, exist_ok=True)
    restored: List[str] = []

    db_dest = os.path.join(DATA_DIR, "tech_vault.db")
    skip_db_restore = False
    if only_if_missing and os.path.exists(db_dest) and _is_valid_sqlite(db_dest):
        local_counts = _vault_row_counts(db_dest)
        if local_counts["stories"] > 0 or local_counts["subscribers"] > 0:
            skip_db_restore = True

    if not skip_db_restore:
        chosen_snap: Optional[Tuple[str, str]] = None
        fallback_empty_snap: Optional[Tuple[str, str]] = None
        with tempfile.TemporaryDirectory(prefix="hf_restore_db_") as tmpdir:
            for candidate in DB_BACKUP_CANDIDATES:
                try:
                    downloaded = hf_hub_download(
                        repo_id=repo_id,
                        filename=candidate,
                        repo_type="dataset",
                        token=token,
                        local_dir=tmpdir,
                    )
                    if not _is_valid_sqlite(downloaded):
                        print(f"[HF SYNC] Skipping invalid remote SQLite snapshot for {candidate}")
                        continue
                    c_counts = _vault_row_counts(downloaded)
                    if c_counts["stories"] > 0 or c_counts["subscribers"] > 0 or not c_counts["has_stories_table"]:
                        chosen_snap = (candidate, downloaded)
                        break
                    if fallback_empty_snap is None:
                        fallback_empty_snap = (candidate, downloaded)
                except Exception as err:
                    print(f"[HF SYNC] Restore notice for {candidate}: {err}")

            selected = chosen_snap or fallback_empty_snap
            if selected is not None:
                cand_name, cand_path = selected
                try:
                    _atomic_replace_file(cand_path, db_dest, remove_sqlite_sidecars=True)
                    restored.append("tech_vault.db" if cand_name == "tech_vault.db" else f"tech_vault.db({cand_name})")
                except Exception as swap_err:
                    print(f"[HF SYNC] Atomic DB restore error: {swap_err}")

    for fname in SYNC_FILES:
        if fname == "tech_vault.db":
            continue
        dest = os.path.join(DATA_DIR, fname)
        if only_if_missing and os.path.exists(dest) and os.path.getsize(dest) > 0:
            continue
        with tempfile.TemporaryDirectory(prefix="hf_restore_") as tmpdir:
            try:
                downloaded = hf_hub_download(
                    repo_id=repo_id,
                    filename=fname,
                    repo_type="dataset",
                    token=token,
                    local_dir=tmpdir,
                )
                mode = 0o600 if fname in ("api_keys.json", ".vault_key") else None
                _atomic_replace_file(downloaded, dest, remove_sqlite_sidecars=False, chmod_mode=mode)
                restored.append(fname)
            except Exception as err:
                print(f"[HF SYNC] Restore notice for {fname}: {err}")

    if restored:
        print(f"[HF SYNC] Restored from {repo_id}: {', '.join(restored)}")
    return {"status": "ok", "restored": restored}


def backup_vault_to_hf(force: bool = False) -> Dict[str, Any]:
    """Creates a verified online SQLite backup snapshot and uploads vault files to HF Dataset."""
    token, repo_id = _get_hf_config()
    if not token or not repo_id:
        return {"status": "skipped", "reason": "HF_TOKEN or HF_DATASET_REPO not set"}

    try:
        from huggingface_hub import HfApi, hf_hub_download
    except ImportError:
        return {"status": "skipped", "reason": "huggingface_hub not installed"}

    api = HfApi(token=token)
    try:
        api.create_repo(repo_id=repo_id, repo_type="dataset", private=True, exist_ok=True)
    except Exception as repo_err:
        print(f"[HF SYNC] Repo check notice: {repo_err}")

    uploaded: List[str] = []
    errors: List[str] = []
    allow_shrink = os.getenv("VAULT_ALLOW_SHRINK", "false").lower() == "true"

    with tempfile.TemporaryDirectory(prefix="hf_backup_") as tmpdir:
        pending_uploads: List[Tuple[str, str]] = []
        db_src = os.path.join(DATA_DIR, "tech_vault.db")
        if os.path.exists(db_src):
            db_snap = os.path.join(tmpdir, "tech_vault.db")
            src_conn = None
            dst_conn = None
            try:
                src_conn = sqlite3.connect(db_src, timeout=15.0)
                dst_conn = sqlite3.connect(db_snap)
                src_conn.backup(dst_conn)
            except Exception as db_err:
                errors.append(f"db_backup: {db_err}")
                print(f"[HF SYNC] DB backup error: {db_err}")
            finally:
                for c in (dst_conn, src_conn):
                    if c is not None:
                        try:
                            c.close()
                        except Exception:
                            pass

            if not errors:
                if not _is_valid_sqlite(db_snap):
                    return {"status": "aborted", "reason": "PRAGMA integrity_check failed on vault snapshot"}
                local_counts = _vault_row_counts(db_snap)
                if not force and local_counts["stories"] == 0 and local_counts["subscribers"] == 0:
                    return {
                        "status": "aborted",
                        "reason": "Refusing to overwrite HF backup with an empty vault database",
                    }

                prev_dir = os.path.join(tmpdir, "prev")
                os.makedirs(prev_dir, exist_ok=True)
                try:
                    remote_prev = hf_hub_download(
                        repo_id=repo_id,
                        filename="tech_vault.db",
                        repo_type="dataset",
                        token=token,
                        local_dir=prev_dir,
                    )
                    if _is_valid_sqlite(remote_prev):
                        rem_counts = _vault_row_counts(remote_prev)
                        if not force and not allow_shrink and rem_counts["stories"] > 0:
                            if local_counts["stories"] == 0 or local_counts["stories"] < int(rem_counts["stories"] * 0.5):
                                return {
                                    "status": "aborted",
                                    "reason": (
                                        f"Remote vault has {rem_counts['stories']} stories vs local "
                                        f"{local_counts['stories']}; refusing unsafe shrink"
                                    ),
                                }
                        if rem_counts["stories"] > 0 or rem_counts["subscribers"] > 0:
                            pending_uploads.append(("tech_vault_prev.db", remote_prev))
                except Exception:
                    pass

                pending_uploads.append(("tech_vault.db", db_snap))

                marker = os.path.join(DATA_DIR, ".weekly_vault_backup_ts")
                last_w = 0.0
                if os.path.exists(marker):
                    try:
                        with open(marker, "r", encoding="utf-8") as mf:
                            last_w = float((mf.read() or "0").strip() or "0")
                    except Exception:
                        last_w = 0.0
                if (time.time() - last_w) >= 7 * 86400 and (local_counts["stories"] > 0 or force):
                    pending_uploads.append(("tech_vault_weekly.db", db_snap))

        for fname in ("health_status.json", "posted_history.json", "api_keys.json", ".vault_key"):
            fpath = os.path.join(DATA_DIR, fname)
            if os.path.exists(fpath) and os.path.getsize(fpath) > 0:
                pending_uploads.append((fname, fpath))

        if pending_uploads:
            committed = False
            try:
                from huggingface_hub import CommitOperationAdd
                if hasattr(api, "create_commit"):
                    ops = [
                        CommitOperationAdd(path_in_repo=repo_path, path_or_fileobj=local_path)
                        for repo_path, local_path in pending_uploads
                    ]
                    api.create_commit(
                        repo_id=repo_id,
                        repo_type="dataset",
                        operations=ops,
                        commit_message="chore(vault): atomic snapshot sync",
                    )
                    uploaded.extend([repo_path for repo_path, _ in pending_uploads])
                    committed = True
            except Exception as commit_err:
                print(f"[HF SYNC] Atomic commit fallback notice: {commit_err}")

            if not committed:
                for repo_path, local_path in pending_uploads:
                    try:
                        api.upload_file(
                            path_or_fileobj=local_path,
                            path_in_repo=repo_path,
                            repo_id=repo_id,
                            repo_type="dataset",
                            commit_message=f"chore(vault): sync {repo_path}",
                        )
                        uploaded.append(repo_path)
                    except Exception as f_err:
                        errors.append(f"{repo_path}: {f_err}")
                        print(f"[HF SYNC] Upload notice for {repo_path}: {f_err}")

            if "tech_vault_weekly.db" in uploaded:
                marker = os.path.join(DATA_DIR, ".weekly_vault_backup_ts")
                fd, m_tmp = tempfile.mkstemp(prefix=".weekly_ts_", dir=DATA_DIR)
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as mf:
                        mf.write(str(time.time()))
                    os.replace(m_tmp, marker)
                except Exception:
                    if os.path.exists(m_tmp):
                        try:
                            os.remove(m_tmp)
                        except OSError:
                            pass

    if uploaded:
        print(f"[HF SYNC] Backed up to {repo_id}: {', '.join(uploaded)}")
    if errors:
        return {"status": "error" if not uploaded else "partial", "uploaded": uploaded, "errors": errors}
    return {"status": "ok", "uploaded": uploaded}
