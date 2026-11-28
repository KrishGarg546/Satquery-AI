"""Persistent CLIP inference worker kept separate from FAISS and OpenCV."""
from __future__ import annotations

import logging
import sys

from PIL import Image

from app.core.errors import ModelUnavailableError
from app.embeddings.clip_embedder import _ClipRuntime, _read_frame, _write_frame

log = logging.getLogger(__name__)


def main() -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    if len(sys.argv) != 4:
        raise SystemExit("expected model name, device and batch size")
    model_name, device, batch_size = sys.argv[1], sys.argv[2], int(sys.argv[3])
    runtime = _ClipRuntime(model_name, device, batch_size)
    input_stream = sys.stdin.buffer
    output_stream = sys.stdout.buffer
    while True:
        try:
            request = _read_frame(input_stream)
        except EOFError:
            break
        if request is None:
            break
        try:
            if request["operation"] == "images":
                images = [Image.frombytes("RGB", size, pixels) for size, pixels in request["payload"]]
                vectors = runtime.embed_images(images)
            elif request["operation"] == "texts":
                vectors = runtime.embed_texts(request["payload"])
            else:
                raise ValueError("Unsupported CLIP worker operation.")
            response = {"ok": True, "vectors": vectors, "status": runtime.status()}
        except Exception as exc:  # noqa: BLE001 - errors are returned to the API process
            if isinstance(exc, ModelUnavailableError):
                error = exc.message
                log.warning("CLIP worker unavailable: %s", error)
            else:
                error = f"{type(exc).__name__}: {exc}"
                log.exception("CLIP worker inference failed")
            response = {"ok": False, "error": error, "status": runtime.status()}
        _write_frame(output_stream, response)


if __name__ == "__main__":
    main()
