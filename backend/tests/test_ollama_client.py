import time

import pytest

from app.core.config import Settings
from app.core.errors import LLMUnavailableError
from app.models.ollama_client import OllamaClient


def client_with(models, ok=True):
    c = OllamaClient(Settings(ollama_host="http://127.0.0.1:9"))
    c._cache = (time.time() + 1000, ok, models)
    return c


def test_model_name_matching():
    c = client_with(["phi3:latest", "moondream:1.8b"])
    assert c.has_model("phi3") and c.has_model("phi3:latest") and c.has_model("moondream")
    assert not c.has_model("phi3:mini") and not c.has_model("llava")


def test_missing_model_message_tells_user_what_to_run():
    with pytest.raises(LLMUnavailableError) as e:
        client_with(["phi3:latest"]).chat([{"role": "user", "content": "x"}], model="llava")
    assert "ollama pull llava" in e.value.message


def test_unreachable_server_message():
    with pytest.raises(LLMUnavailableError) as e:
        client_with([], ok=False).chat([{"role": "user", "content": "x"}])
    assert "ollama serve" in e.value.message
