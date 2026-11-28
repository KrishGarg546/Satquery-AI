from __future__ import annotations

from typing import Protocol, Sequence, runtime_checkable

import numpy as np
from PIL import Image


@runtime_checkable
class Embedder(Protocol):
    """Joint image/text embedder. Both methods MUST return L2-normalised float32 vectors in the
    SAME space, otherwise text-to-patch retrieval is meaningless."""

    name: str
    dim: int

    def embed_images(self, images: Sequence[Image.Image]) -> np.ndarray: ...
    def embed_texts(self, texts: Sequence[str]) -> np.ndarray: ...
    def status(self) -> dict: ...
