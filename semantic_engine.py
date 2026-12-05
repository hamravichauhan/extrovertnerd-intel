"""
Lightweight local semantic embedding engine using fastembed (BAAI/bge-small-en-v1.5 ONNX).
Used for:
1. Cross-source semantic story clustering & deduplication.
2. Chronological Story Arc linking across differently worded headlines.
3. Hybrid vector + FTS5 search in tech_vault.db.

Falls back cleanly to None/empty when fastembed is unavailable or disabled.
"""

import os
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

MODEL_NAME = os.getenv("SEMANTIC_MODEL_NAME", "BAAI/bge-small-en-v1.5")

_MODEL = None
_MODEL_LOAD_FAILED = False
_MODEL_LOCK = threading.Lock()


def _is_enabled() -> bool:
    return os.getenv("ENABLE_SEMANTIC_AI", "true").strip().lower() in ("true", "1", "yes")


def get_embedding_model():
    """Lazily initializes and caches the fastembed TextEmbedding model."""
    global _MODEL, _MODEL_LOAD_FAILED
    if not _is_enabled() or _MODEL_LOAD_FAILED:
        return None
    if _MODEL is not None:
        return _MODEL

    with _MODEL_LOCK:
        if _MODEL is not None:
            return _MODEL
        if _MODEL_LOAD_FAILED:
            return None
        try:
            from fastembed import TextEmbedding
            _MODEL = TextEmbedding(model_name=MODEL_NAME)
            print(f"[SEMANTIC] Loaded lightweight embedding model: {MODEL_NAME}")
            return _MODEL
        except Exception as err:
            _MODEL_LOAD_FAILED = True
            print(f"[SEMANTIC] Embedding model unavailable (using lexical fallback): {err}")
            return None


def get_story_text(story: Dict[str, Any]) -> str:
    title = str(story.get("title") or "").strip()
    summary = str(story.get("summary") or "").strip()
    if summary:
        return f"{title}. {summary[:220]}"
    return title


def _l2_normalize(vec: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(vec))
    return (vec / norm).astype(np.float32) if norm > 1e-12 else vec.astype(np.float32)


def embed_texts(texts: List[str]) -> Optional[List[np.ndarray]]:
    """Batch-embeds a list of strings into L2-normalized float32 numpy vectors."""
    if not texts:
        return []
    model = get_embedding_model()
    if model is None:
        return None
    try:
        vectors = list(model.embed(texts, batch_size=32))
        return [_l2_normalize(np.asarray(v, dtype=np.float32)) for v in vectors]
    except Exception as err:
        print(f"[SEMANTIC] Batch embed notice: {err}")
        return None


def embed_text(text: str) -> Optional[np.ndarray]:
    if not text or not text.strip():
        return None
    res = embed_texts([text.strip()])
    return res[0] if res else None


def cosine_similarity(vec_a: Optional[np.ndarray], vec_b: Optional[np.ndarray]) -> float:
    """Computes cosine similarity for L2-normalized vectors."""
    if vec_a is None or vec_b is None:
        return 0.0
    try:
        return float(np.dot(vec_a, vec_b))
    except Exception:
        return 0.0


def pack_embedding(vec: np.ndarray) -> bytes:
    return np.asarray(vec, dtype=np.float32).tobytes()


def unpack_embedding(blob: bytes) -> Optional[np.ndarray]:
    if not blob:
        return None
    try:
        return np.frombuffer(blob, dtype=np.float32)
    except Exception:
        return None


def store_story_embeddings(stories: List[Dict[str, Any]], conn) -> int:
    """Persists embeddings for stories missing from story_embeddings table."""
    if not stories or not _is_enabled():
        return 0

    ids = [str(s.get("id", "")).strip() for s in stories if s.get("id")]
    if not ids:
        return 0

    placeholders = ",".join("?" for _ in ids)
    existing = {
        row[0]
        for row in conn.execute(
            f"SELECT story_id FROM story_embeddings WHERE story_id IN ({placeholders})",
            ids,
        ).fetchall()
    }

    missing = [s for s in stories if s.get("id") and str(s["id"]) not in existing]
    if not missing:
        return 0

    # Reuse precomputed vectors from clustering when present
    to_embed_idx = []
    to_embed_texts = []
    vectors: List[Optional[np.ndarray]] = []
    for i, s in enumerate(missing):
        pre = s.get("_semantic_vec")
        if isinstance(pre, np.ndarray):
            vectors.append(pre)
        else:
            vectors.append(None)
            to_embed_idx.append(i)
            to_embed_texts.append(get_story_text(s))

    if to_embed_texts:
        computed = embed_texts(to_embed_texts)
        if computed is None:
            return 0
        for idx, vec in zip(to_embed_idx, computed):
            vectors[idx] = vec

    now_iso = datetime.now(timezone.utc).isoformat()
    inserted = 0
    for s, vec in zip(missing, vectors):
        if vec is None:
            continue
        conn.execute(
            """
            INSERT OR REPLACE INTO story_embeddings (story_id, embedding, created_at)
            VALUES (?, ?, ?)
            """,
            (str(s["id"]), pack_embedding(vec), now_iso),
        )
        inserted += 1
    return inserted


def semantic_search_candidates(
    query: str,
    conn,
    limit: int = 25,
    min_sim: float = 0.48,
    max_scan: int = 1500,
) -> List[Tuple[str, float]]:
    """Returns top (story_id, similarity) pairs by cosine similarity against stored vectors."""
    q_vec = embed_text(query)
    if q_vec is None:
        return []

    rows = conn.execute(
        """
        SELECT e.story_id, e.embedding
        FROM story_embeddings e
        JOIN stories s ON s.id = e.story_id
        ORDER BY s.harvested_at DESC
        LIMIT ?
        """,
        (max_scan,),
    ).fetchall()
    if not rows:
        return []

    story_ids: List[str] = []
    mat_rows: List[np.ndarray] = []
    dim = q_vec.shape[0]
    for r in rows:
        vec = unpack_embedding(r[1])
        if vec is not None and vec.shape[0] == dim:
            story_ids.append(str(r[0]))
            mat_rows.append(vec)

    if not mat_rows:
        return []

    matrix = np.vstack(mat_rows)
    sims = matrix @ q_vec
    top_indices = np.argsort(sims)[::-1][:limit]
    return [
        (story_ids[i], float(sims[i]))
        for i in top_indices
        if float(sims[i]) >= min_sim
    ]


def backfill_missing_embeddings(batch_limit: int = 2500) -> int:
    """Embeds any existing stories in tech_vault.db that lack a vector in story_embeddings."""
    if not _is_enabled() or get_embedding_model() is None:
        return 0
    try:
        from vault import get_db_connection
        conn = get_db_connection()
        rows = conn.execute(
            """
            SELECT s.id, s.title, s.summary
            FROM stories s
            LEFT JOIN story_embeddings e ON s.id = e.story_id
            WHERE e.story_id IS NULL
            ORDER BY s.harvested_at DESC
            LIMIT ?
            """,
            (batch_limit,),
        ).fetchall()
        if not rows:
            conn.close()
            return 0
        stories = [{"id": r[0], "title": r[1], "summary": r[2]} for r in rows]
        inserted = store_story_embeddings(stories, conn)
        conn.commit()
        conn.close()
        if inserted:
            print(f"[SEMANTIC] Backfilled {inserted} historical story embeddings.")
        return inserted
    except Exception as err:
        print(f"[SEMANTIC] Backfill notice: {err}")
        return 0
