"""Per-image FAISS index (inner product on L2-normalised vectors == cosine similarity)."""
from __future__ import annotations

import json
import threading
from collections import OrderedDict
from pathlib import Path

import faiss
import numpy as np

from app.core.config import Settings
from app.core.errors import AppError, NotFoundError

_CACHE: "OrderedDict[str, tuple[faiss.Index, dict]]" = OrderedDict()
_LOCK = threading.Lock()
_MAX_CACHED = 8


def _paths(settings: Settings, image_id: str) -> tuple[Path, Path]:
    base = settings.path("indices")
    return base / f"{image_id}.faiss", base / f"{image_id}.json"


def build_index(settings: Settings, image_id: str, vectors: np.ndarray, embedder_name: str) -> None:
    vectors = np.ascontiguousarray(vectors, dtype=np.float32)
    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(vectors)
    fpath, mpath = _paths(settings, image_id)
    faiss.write_index(index, str(fpath))
    meta = {"embedder": embedder_name, "dim": int(vectors.shape[1]), "count": int(vectors.shape[0])}
    mpath.write_text(json.dumps(meta))
    with _LOCK:
        _CACHE[image_id] = (index, meta)


def load_index(settings: Settings, image_id: str) -> tuple[faiss.Index, dict]:
    with _LOCK:
        if image_id in _CACHE:
            _CACHE.move_to_end(image_id)
            return _CACHE[image_id]
    fpath, mpath = _paths(settings, image_id)
    if not fpath.exists() or not mpath.exists():
        raise NotFoundError("No patch index exists for this image (embeddings were not generated).")
    index = faiss.read_index(str(fpath))
    meta = json.loads(mpath.read_text())
    with _LOCK:
        _CACHE[image_id] = (index, meta)
        while len(_CACHE) > _MAX_CACHED:
            _CACHE.popitem(last=False)
    return index, meta


def drop_index(settings: Settings, image_id: str) -> None:
    with _LOCK:
        _CACHE.pop(image_id, None)
    for p in _paths(settings, image_id):
        p.unlink(missing_ok=True)


def search(settings: Settings, image_id: str, query_vec: np.ndarray, k: int, embedder_name: str):
    """Return [(patch_idx, score)] best first. Refuses to mix embedding spaces."""
    index, meta = load_index(settings, image_id)
    if meta["embedder"] != embedder_name:
        raise AppError(
            f"Index was built with '{meta['embedder']}' but the active embedder is '{embedder_name}'. "
            "Re-index the image (POST /api/images/{id}/reindex).", code="embedding_mismatch", status_code=409)
    q = np.ascontiguousarray(query_vec.reshape(1, -1), dtype=np.float32)
    scores, ids = index.search(q, min(k, index.ntotal))
    return [(int(i), float(s)) for i, s in zip(ids[0], scores[0]) if i >= 0]
