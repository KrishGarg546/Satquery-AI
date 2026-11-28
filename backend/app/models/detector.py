"""Optional object detector (Ultralytics YOLO, ideally DOTA-trained OBB weights for aerial imagery).

Disabled unless `SATQUERY_DETECTOR_WEIGHTS` points to a weights file AND `ultralytics` is installed.
COCO-trained weights perform poorly on overhead imagery, which is why none is bundled.
"""
from __future__ import annotations

import logging
import threading
from collections import Counter
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)


class Detector:
    def __init__(self, weights: str | None):
        self.weights = weights
        self._model = None
        self._lock = threading.Lock()

    def unavailable_reason(self) -> str | None:
        if not self.weights:
            return "No detector configured (set SATQUERY_DETECTOR_WEIGHTS to a YOLO weights file)."
        if not Path(self.weights).exists():
            return f"Detector weights not found at {self.weights}."
        try:
            import ultralytics  # noqa: F401
        except ImportError:
            return "`ultralytics` is not installed (pip install -r backend/requirements-optional.txt)."
        return None

    def detect(self, rgb: np.ndarray, conf: float = 0.25) -> dict:
        reason = self.unavailable_reason()
        if reason:
            raise RuntimeError(reason)
        with self._lock:
            if self._model is None:
                from ultralytics import YOLO
                self._model = YOLO(self.weights)
        res = self._model.predict(rgb[..., ::-1], imgsz=1024, conf=conf, verbose=False, device="cpu")[0]
        names = res.names
        dets = []
        boxes = res.obb if getattr(res, "obb", None) is not None else res.boxes
        if boxes is not None and len(boxes):
            xyxy = boxes.xyxy.cpu().numpy()
            cls = boxes.cls.cpu().numpy().astype(int)
            cf = boxes.conf.cpu().numpy()
            for b, c, s in zip(xyxy, cls, cf):
                dets.append({"label": names[int(c)], "confidence": float(s),
                             "bbox": [float(v) for v in b]})
        return {"detections": dets[:200], "counts": dict(Counter(d["label"] for d in dets)),
                "total": len(dets)}
