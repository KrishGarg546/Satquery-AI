"""Process-wide service container (lazy model handles). Tests can swap members via set_services()."""
from __future__ import annotations

from app.core.config import Settings, get_settings
from app.embeddings.base import Embedder
from app.embeddings.clip_embedder import ClipEmbedder
from app.models.detector import Detector
from app.models.ollama_client import OllamaClient


class Services:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.llm = OllamaClient(settings)
        self.embedder: Embedder = ClipEmbedder(settings.clip_model, settings.device, settings.embed_batch_size)
        self.detector = Detector(settings.detector_weights)


_services: Services | None = None


def get_services() -> Services:
    global _services
    if _services is None:
        _services = Services(get_settings())
    return _services


def set_services(services: Services | None) -> None:
    global _services
    _services = services
