"""Thin Ollama HTTP client: availability, chat (blocking + streaming), vision captioning."""
from __future__ import annotations

import base64
import json
import logging
import time
from typing import Iterator

import httpx

from app.core.config import Settings
from app.core.errors import LLMUnavailableError

log = logging.getLogger(__name__)


class OllamaClient:
    def __init__(self, settings: Settings):
        self.s = settings
        self._cache: tuple[float, bool, list[str]] = (0.0, False, [])

    # -- availability --------------------------------------------------------
    def refresh(self, force: bool = False) -> tuple[bool, list[str]]:
        ts, ok, models = self._cache
        if not force and time.time() - ts < 5:
            return ok, models
        try:
            r = httpx.get(f"{self.s.ollama_host}/api/tags", timeout=2.0)
            r.raise_for_status()
            models = [m["name"] for m in r.json().get("models", [])]
            ok = True
        except Exception:  # noqa: BLE001
            ok, models = False, []
        self._cache = (time.time(), ok, models)
        return ok, models

    def available(self) -> bool:
        return self.refresh()[0]

    def installed_models(self) -> list[str]:
        return self.refresh()[1]

    def has_model(self, name: str) -> bool:
        models = self.installed_models()
        if ":" in name:
            return name in models
        return any(m == name or m.startswith(name + ":") for m in models)

    def _require(self, model: str) -> None:
        ok, _ = self.refresh()
        if not ok:
            raise LLMUnavailableError(
                "ollama", f"Ollama is not reachable at {self.s.ollama_host}. Start it with `ollama serve`.")
        if not self.has_model(model):
            raise LLMUnavailableError(model, f"Model '{model}' is not installed. Run: ollama pull {model}")

    # -- chat ------------------------------------------------------------------
    def _payload(self, messages, model, stream, json_mode, keep_alive=None, num_predict=None) -> dict:
        opts = {"temperature": self.s.llm_temperature, "num_ctx": self.s.llm_num_ctx}
        if num_predict:
            opts["num_predict"] = num_predict
        p = {"model": model, "messages": messages, "stream": stream, "options": opts,
             "keep_alive": keep_alive if keep_alive is not None else self.s.ollama_keep_alive}
        if json_mode:
            p["format"] = "json"
        return p

    def chat(self, messages: list[dict], model: str | None = None, json_mode: bool = False,
             num_predict: int | None = None, keep_alive: str | int | None = None) -> str:
        model = model or self.s.llm_model
        self._require(model)
        try:
            r = httpx.post(f"{self.s.ollama_host}/api/chat", timeout=self.s.llm_timeout_s,
                           json=self._payload(messages, model, False, json_mode, keep_alive, num_predict))
            r.raise_for_status()
            return r.json()["message"]["content"].strip()
        except httpx.HTTPError as e:
            raise LLMUnavailableError(model, f"Ollama request failed: {e}") from e

    def stream_chat(self, messages: list[dict], model: str | None = None) -> Iterator[str]:
        model = model or self.s.llm_model
        self._require(model)
        try:
            with httpx.stream("POST", f"{self.s.ollama_host}/api/chat", timeout=self.s.llm_timeout_s,
                              json=self._payload(messages, model, True, False)) as r:
                r.raise_for_status()
                for line in r.iter_lines():
                    if not line:
                        continue
                    chunk = json.loads(line)
                    if chunk.get("error"):
                        raise LLMUnavailableError(model, chunk["error"])
                    piece = chunk.get("message", {}).get("content", "")
                    if piece:
                        yield piece
                    if chunk.get("done"):
                        break
        except httpx.HTTPError as e:
            raise LLMUnavailableError(model, f"Ollama request failed: {e}") from e

    def describe_image(self, image_bytes: bytes, prompt: str, model: str | None = None) -> str:
        """Caption with the vision model, then unload it (keep_alive=0) so Phi-3 can load in RAM."""
        model = model or self.s.vision_model
        msg = [{"role": "user", "content": prompt, "images": [base64.b64encode(image_bytes).decode()]}]
        return self.chat(msg, model=model, keep_alive=0, num_predict=300)
