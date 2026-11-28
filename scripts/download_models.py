"""Pre-download the CLIP weights so the first upload is not blocked by a ~600 MB download."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.core.config import get_settings  # noqa: E402
from app.embeddings.clip_embedder import ClipEmbedder  # noqa: E402

s = get_settings()
emb = ClipEmbedder(s.clip_model, s.device)
print(f"Downloading / loading {s.clip_model} ...")
emb.embed_texts(["a satellite photo of a river"])
print("OK:", emb.status())
