"""
ExtrovertNerd B2B Agency & White-Label Workspace Engine
Provides:
1. Multi-tenant white-label workspace configuration (brand name, tagline, footer, custom RSS feeds, Slack webhook).
2. Human-in-the-loop staging & approval queue for social/newsletter dispatches before live client publication.
STRICT DESIGN: Zero emojis, 100% institutional formatting.
"""

import json
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional
from vault import get_db_connection


def init_agency_tables():
    """Initializes workspaces and approval_queue tables in tech_vault.db."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS workspaces (
            workspace_id TEXT PRIMARY KEY,
            owner TEXT DEFAULT '',
            brand_name TEXT NOT NULL,
            brand_tagline TEXT,
            footer_text TEXT,
            accent_color TEXT DEFAULT '#38bdf8',
            custom_feeds_json TEXT DEFAULT '[]',
            slack_webhook_url TEXT DEFAULT '',
            require_approval INTEGER DEFAULT 1,
            created_at TEXT
        );
    """)
    try:
        cur.execute("ALTER TABLE workspaces ADD COLUMN owner TEXT DEFAULT '';")
    except Exception:
        pass
    cur.execute("""
        CREATE TABLE IF NOT EXISTS approval_queue (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            workspace_id TEXT NOT NULL DEFAULT 'default',
            platform TEXT NOT NULL,
            title TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            status TEXT DEFAULT 'PENDING',
            created_at TEXT NOT NULL,
            reviewed_at TEXT,
            reviewed_by TEXT
        );
    """)
    conn.commit()
    conn.close()


def create_or_update_workspace(
    workspace_id: str,
    brand_name: str,
    brand_tagline: str = "Institutional Tech Intelligence",
    footer_text: str = "",
    accent_color: str = "#38bdf8",
    custom_feeds: Optional[List[str]] = None,
    slack_webhook_url: str = "",
    require_approval: bool = True,
    owner: str = "",
    is_admin: bool = False,
) -> Dict[str, Any]:
    init_agency_tables()
    clean_id = workspace_id.strip().lower().replace(" ", "_")
    clean_owner = str(owner or "").strip()
    now_iso = datetime.now(timezone.utc).isoformat()
    feeds_json = json.dumps(custom_feeds or [])
    conn = get_db_connection()
    existing = conn.execute("SELECT owner FROM workspaces WHERE workspace_id = ?", (clean_id,)).fetchone()
    if existing and not is_admin:
        existing_owner = str(existing[0] or "").strip()
        if existing_owner and existing_owner != clean_owner:
            conn.close()
            raise PermissionError("Workspace belongs to a different owner.")
    effective_owner = str(existing[0] or clean_owner).strip() if existing else clean_owner
    conn.execute("""
        INSERT INTO workspaces (
            workspace_id, owner, brand_name, brand_tagline, footer_text,
            accent_color, custom_feeds_json, slack_webhook_url, require_approval, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(workspace_id) DO UPDATE SET
            owner = COALESCE(NULLIF(workspaces.owner, ''), excluded.owner),
            brand_name = excluded.brand_name,
            brand_tagline = excluded.brand_tagline,
            footer_text = excluded.footer_text,
            accent_color = excluded.accent_color,
            custom_feeds_json = excluded.custom_feeds_json,
            slack_webhook_url = excluded.slack_webhook_url,
            require_approval = excluded.require_approval
    """, (
        clean_id, effective_owner, brand_name, brand_tagline, footer_text,
        accent_color, feeds_json, slack_webhook_url, 1 if require_approval else 0, now_iso
    ))
    conn.commit()
    conn.close()
    return get_workspace(clean_id)


def get_workspace(workspace_id: str) -> Optional[Dict[str, Any]]:
    init_agency_tables()
    conn = get_db_connection()
    row = conn.execute("SELECT * FROM workspaces WHERE workspace_id = ?", (workspace_id,)).fetchone()
    conn.close()
    if not row:
        return None
    d = dict(row)
    try:
        d["custom_feeds"] = json.loads(d.get("custom_feeds_json") or "[]")
    except Exception:
        d["custom_feeds"] = []
    d["require_approval"] = bool(d.get("require_approval", 1))
    return d


def list_workspaces(owner: Optional[str] = None, is_admin: bool = False) -> List[Dict[str, Any]]:
    init_agency_tables()
    conn = get_db_connection()
    if is_admin or owner is None:
        rows = conn.execute("SELECT workspace_id FROM workspaces ORDER BY created_at DESC").fetchall()
    else:
        rows = conn.execute(
            "SELECT workspace_id FROM workspaces WHERE owner = ? ORDER BY created_at DESC",
            (str(owner).strip(),),
        ).fetchall()
    conn.close()
    return [ws for r in rows if (ws := get_workspace(r[0]))]


def enqueue_for_approval(
    workspace_id: str,
    platform: str,
    title: str,
    payload: Dict[str, Any]
) -> int:
    init_agency_tables()
    conn = get_db_connection()
    cur = conn.execute("""
        INSERT INTO approval_queue (workspace_id, platform, title, payload_json, status, created_at)
        VALUES (?, ?, ?, ?, 'PENDING', ?)
    """, (workspace_id, platform, title, json.dumps(payload), datetime.now(timezone.utc).isoformat()))
    item_id = cur.lastrowid
    conn.commit()
    conn.close()
    return int(item_id)


def list_pending_approvals(
    workspace_id: Optional[str] = None,
    status: str = "PENDING",
    owner: Optional[str] = None,
    is_admin: bool = False,
) -> List[Dict[str, Any]]:
    init_agency_tables()
    conn = get_db_connection()
    if is_admin or owner is None:
        if workspace_id:
            rows = conn.execute(
                "SELECT * FROM approval_queue WHERE workspace_id = ? AND status = ? ORDER BY id DESC",
                (workspace_id, status),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM approval_queue WHERE status = ? ORDER BY id DESC",
                (status,),
            ).fetchall()
    else:
        clean_owner = str(owner).strip()
        if workspace_id:
            rows = conn.execute(
                """
                SELECT q.* FROM approval_queue q
                JOIN workspaces w ON w.workspace_id = q.workspace_id
                WHERE q.workspace_id = ? AND q.status = ? AND w.owner = ?
                ORDER BY q.id DESC
                """,
                (workspace_id, status, clean_owner),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT q.* FROM approval_queue q
                JOIN workspaces w ON w.workspace_id = q.workspace_id
                WHERE q.status = ? AND w.owner = ?
                ORDER BY q.id DESC
                """,
                (status, clean_owner),
            ).fetchall()
    conn.close()
    items = []
    for r in rows:
        d = dict(r)
        try:
            d["payload"] = json.loads(d.get("payload_json") or "{}")
        except Exception:
            d["payload"] = {}
        items.append(d)
    return items


def review_approval_item(
    item_id: int,
    decision: str,
    reviewer: str = "admin",
    owner: Optional[str] = None,
    is_admin: bool = False,
) -> Optional[Dict[str, Any]]:
    init_agency_tables()
    clean_dec = decision.strip().upper()
    if clean_dec not in ("APPROVED", "REJECTED"):
        raise ValueError("Decision must be 'APPROVED' or 'REJECTED'.")
    conn = get_db_connection()
    if not is_admin and owner is not None:
        own_row = conn.execute(
            """
            SELECT w.owner FROM approval_queue q
            LEFT JOIN workspaces w ON w.workspace_id = q.workspace_id
            WHERE q.id = ?
            """,
            (item_id,),
        ).fetchone()
        if not own_row:
            conn.close()
            return None
        ws_owner = str(own_row[0] or "").strip()
        if ws_owner != str(owner).strip():
            conn.close()
            raise PermissionError("Approval item belongs to a different owner.")
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute("""
        UPDATE approval_queue
        SET status = ?, reviewed_at = ?, reviewed_by = ?
        WHERE id = ?
    """, (clean_dec, now_iso, reviewer, item_id))
    conn.commit()
    row = conn.execute("SELECT * FROM approval_queue WHERE id = ?", (item_id,)).fetchone()
    conn.close()
    if not row:
        return None
    d = dict(row)
    try:
        d["payload"] = json.loads(d.get("payload_json") or "{}")
    except Exception:
        d["payload"] = {}
    return d
