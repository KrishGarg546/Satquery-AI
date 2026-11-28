"""CLIP joint image/text embedder, isolated from FAISS native runtimes."""
from __future__ import annotations

import atexit
import logging
import os
import pickle
import struct
import subprocess
import sys
import threading
from pathlib import Path
from typing import Sequence

import numpy as np
from PIL import Image

from app.core.errors import ModelUnavailableError

log = logging.getLogger(__name__)
_HEADER = struct.Struct("!I")
_MAX_MESSAGE_BYTES = 512 * 1024 * 1024


def _read_exact(stream, size: int, *, allow_eof: bool = False) -> bytes | None:
    chunks = bytearray()
    while len(chunks) < size:
        chunk = stream.read(size - len(chunks))
        if not chunk:
            if allow_eof and not chunks:
                return None
            raise EOFError("CLIP worker closed its output stream.")
        chunks.extend(chunk)
    return bytes(chunks)


def _read_frame(stream):
    header = _read_exact(stream, _HEADER.size, allow_eof=True)
    if header is None:
        return None
    size = _HEADER.unpack(header)[0]
    if size > _MAX_MESSAGE_BYTES:
        raise ValueError("CLIP worker message is too large.")
    return pickle.loads(_read_exact(stream, size))


def _write_frame(stream, value) -> None:
    payload = pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL)
    if len(payload) > _MAX_MESSAGE_BYTES:
        raise ValueError("CLIP worker message is too large.")
    frame = memoryview(_HEADER.pack(len(payload)) + payload)
    while frame:
        written = stream.write(frame)
        if not written:
            raise BrokenPipeError("Could not write to the CLIP worker.")
        frame = frame[written:]
    stream.flush()


class _ClipRuntime:
    def __init__(self, model_name: str, device: str = "cpu", batch_size: int = 16):
        self.model_name = model_name
        self.requested_device = device
        self.batch_size = max(1, batch_size)
        self.dim = 512
        self._model = None
        self._processor = None
        self._torch = None
        self._device = device
        self._text_cache: dict[str, np.ndarray] = {}
        self._last_error: str | None = None

    def _load(self) -> None:
        if self._model is not None:
            return
        try:
            import torch
            from transformers import CLIPModel, CLIPProcessor
        except ImportError as exc:
            self._last_error = "torch/transformers not installed"
            raise ModelUnavailableError(
                "clip", "CLIP needs `torch` and `transformers` (pip install -r backend/requirements.txt)."
            ) from exc
        try:
            torch.set_num_threads(max(1, min(2, os.cpu_count() or 1)))
            try:
                torch.set_num_interop_threads(1)
            except RuntimeError:
                pass
            log.info("Loading CLIP model %s ...", self.model_name)
            device = self.requested_device
            if device == "auto":
                device = "mps" if torch.backends.mps.is_available() else "cpu"
            self._processor = CLIPProcessor.from_pretrained(self.model_name)
            model = CLIPModel.from_pretrained(self.model_name)
            self._model = model.to(device).eval()
            self._device, self._torch = device, torch
            self.dim = int(model.config.projection_dim)
            self._last_error = None
            log.info("CLIP ready on %s (dim=%d)", device, self.dim)
        except Exception as exc:  # noqa: BLE001 - network / disk / corrupt cache
            self._last_error = str(exc)[:300]
            raise ModelUnavailableError(
                "clip",
                f"CLIP model '{self.model_name}' could not be loaded ({self._last_error}). "
                "The first run downloads ~600 MB from Hugging Face; check your connection, "
                "or pre-download it with scripts/download_models.py.",
            ) from exc

    def status(self) -> dict:
        return {
            "loaded": self._model is not None,
            "device": self._device,
            "dim": self.dim,
            "error": self._last_error,
        }

    @staticmethod
    def _norm(features: np.ndarray) -> np.ndarray:
        return (features / np.clip(np.linalg.norm(features, axis=1, keepdims=True), 1e-9, None)).astype(np.float32)

    @staticmethod
    def _tensor(output):
        if hasattr(output, "pooler_output"):
            return output.pooler_output
        return output

    def embed_images(self, images: Sequence[Image.Image]) -> np.ndarray:
        self._load()
        chunks = []
        for offset in range(0, len(images), self.batch_size):
            batch = [image.convert("RGB") for image in images[offset:offset + self.batch_size]]
            inputs = self._processor(images=batch, return_tensors="pt").to(self._device)
            with self._torch.inference_mode():
                features = self._tensor(self._model.get_image_features(**inputs))
            chunks.append(features.cpu().numpy())
        if not chunks:
            return np.empty((0, self.dim), dtype=np.float32)
        return self._norm(np.concatenate(chunks, axis=0))

    def embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        self._load()
        missing = [text for text in dict.fromkeys(texts) if text not in self._text_cache]
        if missing:
            inputs = self._processor(text=missing, return_tensors="pt", padding=True,
                                     truncation=True, max_length=77).to(self._device)
            with self._torch.inference_mode():
                features = self._tensor(self._model.get_text_features(**inputs))
            normalized = self._norm(features.cpu().numpy())
            for text, vector in zip(missing, normalized):
                self._text_cache[text] = vector
        return np.stack([self._text_cache[text] for text in texts]).astype(np.float32)


class ClipEmbedder:
    dim = 512

    def __init__(self, model_name: str, device: str = "cpu", batch_size: int = 16):
        self.name = f"clip:{model_name}"
        self.model_name = model_name
        self.requested_device = device
        self.batch_size = max(1, batch_size)
        self._device = device
        self._loaded = False
        self._last_error: str | None = None
        self._worker_failed = False
        self._worker: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._text_cache: dict[str, np.ndarray] = {}
        atexit.register(self.close)

    def _ensure_worker(self) -> subprocess.Popen:
        if self._worker_failed:
            raise ModelUnavailableError("clip", self._last_error or "The isolated CLIP worker failed.")
        if self._worker is not None:
            if self._worker.poll() is None:
                return self._worker
            self._fail_worker(f"The isolated CLIP worker exited with code {self._worker.returncode}.")
            raise ModelUnavailableError("clip", self._last_error or "The isolated CLIP worker failed.")
        command = [
            sys.executable,
            "-m",
            "app.embeddings.clip_worker",
            self.model_name,
            self.requested_device,
            str(self.batch_size),
        ]
        try:
            self._worker = subprocess.Popen(
                command,
                cwd=Path(__file__).resolve().parents[2],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=None,
            )
        except OSError as exc:
            self._worker_failed = True
            self._last_error = f"Could not start the isolated CLIP worker: {exc}"
            raise ModelUnavailableError("clip", self._last_error) from exc
        return self._worker

    def _fail_worker(self, message: str) -> None:
        self._worker_failed = True
        self._loaded = False
        self._last_error = message
        self._stop_worker()

    def _stop_worker(self) -> None:
        worker = self._worker
        self._worker = None
        if worker is None:
            return
        if worker.stdin is not None:
            worker.stdin.close()
        try:
            worker.wait(timeout=5)
        except subprocess.TimeoutExpired:
            worker.terminate()
            try:
                worker.wait(timeout=2)
            except subprocess.TimeoutExpired:
                worker.kill()
                worker.wait()
        if worker.stdout is not None:
            worker.stdout.close()

    def _request(self, operation: str, payload):
        worker = self._ensure_worker()
        if worker.stdin is None or worker.stdout is None:
            self._fail_worker("The isolated CLIP worker pipes were not available.")
            raise ModelUnavailableError("clip", self._last_error or "The isolated CLIP worker failed.")
        try:
            _write_frame(worker.stdin, {"operation": operation, "payload": payload})
            response = _read_frame(worker.stdout)
            if response is None:
                raise EOFError("The isolated CLIP worker closed unexpectedly.")
        except Exception as exc:
            message = f"The isolated CLIP worker failed: {type(exc).__name__}: {exc}"
            self._fail_worker(message)
            raise ModelUnavailableError("clip", message) from exc
        status = response.get("status", {})
        self._loaded = bool(status.get("loaded", self._loaded))
        self._device = str(status.get("device", self._device))
        self.dim = int(status.get("dim", self.dim))
        if not response.get("ok"):
            self._last_error = response.get("error") or status.get("error") or "CLIP inference failed."
            raise ModelUnavailableError("clip", self._last_error)
        self._last_error = None
        return np.asarray(response["vectors"], dtype=np.float32)

    def status(self) -> dict:
        with self._lock:
            if self._worker is not None and self._worker.poll() is not None and not self._worker_failed:
                self._fail_worker(f"The isolated CLIP worker exited with code {self._worker.returncode}.")
            return {
                "name": self.name,
                "loaded": self._loaded,
                "device": self._device,
                "dim": self.dim,
                "error": self._last_error,
            }

    def embed_images(self, images: Sequence[Image.Image]) -> np.ndarray:
        if not images:
            return np.empty((0, self.dim), dtype=np.float32)
        chunks = []
        with self._lock:
            for offset in range(0, len(images), self.batch_size):
                payload = []
                for image in images[offset:offset + self.batch_size]:
                    rgb = image.convert("RGB")
                    payload.append((rgb.size, rgb.tobytes()))
                chunks.append(self._request("images", payload))
        return np.concatenate(chunks, axis=0)

    def embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        with self._lock:
            missing = [text for text in dict.fromkeys(texts) if text not in self._text_cache]
            if missing:
                vectors = self._request("texts", missing)
                for text, vector in zip(missing, vectors):
                    self._text_cache[text] = vector
            return np.stack([self._text_cache[text] for text in texts]).astype(np.float32)

    def close(self) -> None:
        with self._lock:
            self._stop_worker()
