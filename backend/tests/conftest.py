"""Test fixtures.

The CLIP embedder and Ollama are replaced by small *test doubles* so the suite runs offline:
- ColorEmbedder: image and text embeddings live in the same colour-histogram space, so FAISS
  retrieval can be verified end to end (e.g. "water" must rank blue patches first).
- FakeLLM: records the messages it receives so tests can assert grounding / history are passed.
The doubles exist only under tests/. The product code never falls back to fake models.
"""
import os
import sys
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="satquery-tests-")
os.environ["SATQUERY_DATA_DIR"] = _TMP
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.errors import ModelUnavailableError  # noqa: E402
from app.main import app  # noqa: E402
from app.services.registry import Services, set_services  # noqa: E402

GROUPS = [  # (keywords, prototype colour)
    (("water", "river", "lake", "sea"), (45, 95, 150)),
    (("forest", "tree"), (35, 85, 40)),
    (("vegetation", "green", "grass", "agricultur", "crop", "field", "pasture", "meadow"), (100, 165, 80)),
    (("building", "urban", "residential", "industrial", "road", "city", "house"), (120, 120, 122)),
    (("bare", "soil", "desert", "barren"), (175, 150, 105)),
]
_PROTO = np.array([c for _, c in GROUPS], np.float32)


class ColorEmbedder:
    """Image vector = fraction of pixels nearest to each prototype colour; text vector = one-hot of the
    matching group. Cosine similarity therefore ranks patches by how much of the queried class they contain."""

    name = "test:color-fractions"
    dim = len(GROUPS)

    @staticmethod
    def _img(im) -> np.ndarray:
        px = np.asarray(im.convert("RGB").resize((64, 64)), np.float32).reshape(-1, 3)
        nearest = np.argmin(((px[:, None, :] - _PROTO[None]) ** 2).sum(-1), axis=1)
        f = np.bincount(nearest, minlength=len(GROUPS)).astype(np.float32)
        return f / (np.linalg.norm(f) or 1.0)

    def embed_images(self, images):
        return np.stack([self._img(im) for im in images]).astype(np.float32)

    def embed_texts(self, texts):
        out = []
        for t in texts:
            tl = t.lower()
            v = np.zeros(len(GROUPS), np.float32)
            hit = next((i for i, (keys, _) in enumerate(GROUPS) if any(k in tl for k in keys)), None)
            if hit is None:
                v += 1.0
            else:
                v[hit] = 1.0
            out.append(v / np.linalg.norm(v))
        return np.stack(out).astype(np.float32)

    def status(self):
        return {"name": self.name, "loaded": True, "device": "cpu", "dim": self.dim, "error": None}


class BrokenEmbedder(ColorEmbedder):
    name = "test:broken"

    def embed_images(self, images):
        raise ModelUnavailableError("clip", "CLIP unavailable in this test")

    embed_texts = embed_images


class FakeLLM:
    def __init__(self):
        self.calls: list[list[dict]] = []

    def refresh(self, force=False):
        return True, ["phi3:latest", "moondream:latest"]

    def available(self):
        return True

    def installed_models(self):
        return ["phi3:latest", "moondream:latest"]

    def has_model(self, name):
        return True

    def describe_image(self, image_bytes, prompt, model=None):
        return "A synthetic caption describing fields, a river and a built-up block."

    def chat(self, messages, **kw):
        self.calls.append(messages)
        return "LLM summary based on tool results."

    def stream_chat(self, messages, model=None):
        self.calls.append(messages)
        for tok in ["Grounded ", "answer ", "from ", "tools."]:
            yield tok


@pytest.fixture(scope="session")
def settings():
    return get_settings()


@pytest.fixture()
def fake_llm():
    return FakeLLM()


@pytest.fixture()
def services(settings, fake_llm):
    svc = Services(settings)
    svc.embedder = ColorEmbedder()
    svc.llm = fake_llm
    set_services(svc)
    yield svc
    set_services(None)


@pytest.fixture()
def client(services):
    with TestClient(app) as c:
        yield c


def load_sample(client, name):
    r = client.post(f"/api/samples/{name}/load")
    assert r.status_code == 201, r.text
    img = client.get(f"/api/images/{r.json()['id']}").json()
    assert img["status"] == "ready", img
    return img


@pytest.fixture()
def img_a(client):
    return load_sample(client, "synthetic_scene_a.png")


@pytest.fixture()
def img_b(client):
    return load_sample(client, "synthetic_scene_b.png")
