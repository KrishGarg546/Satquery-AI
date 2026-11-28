"""Visual difference between two rasters (NOT temporal change detection)."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

_GRID_NAMES = [
    ["top-left", "top-centre", "top-right"],
    ["middle-left", "centre", "middle-right"],
    ["bottom-left", "bottom-centre", "bottom-right"],
]


@dataclass
class DiffResult:
    changed_percent: float
    mean_abs_diff: float
    threshold: float
    resized_b: bool
    normalized: bool
    regions: list[dict]          # 3x3 grid cells sorted by changed percent
    heatmap_rgb: np.ndarray      # uint8 (H, W, 3) overlay on image A


def _match_stats(src: np.ndarray, ref: np.ndarray) -> np.ndarray:
    out = np.empty_like(src, dtype=np.float32)
    for c in range(3):
        s, r = src[..., c].astype(np.float32), ref[..., c].astype(np.float32)
        sd = s.std() or 1.0
        out[..., c] = (s - s.mean()) / sd * r.std() + r.mean()
    return np.clip(out, 0, 255).astype(np.uint8)


def visual_difference(a: np.ndarray, b: np.ndarray, normalize: bool = True) -> DiffResult:
    h, w = a.shape[:2]
    resized = b.shape[:2] != (h, w)
    if resized:
        b = cv2.resize(b, (w, h), interpolation=cv2.INTER_AREA)
    if normalize:
        b = _match_stats(b, a)
    ga = cv2.GaussianBlur(a, (5, 5), 0).astype(np.float32)
    gb = cv2.GaussianBlur(b, (5, 5), 0).astype(np.float32)
    diff = np.abs(ga - gb).mean(axis=2)
    d8 = np.clip(diff, 0, 255).astype(np.uint8)
    otsu, _ = cv2.threshold(d8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    thr = float(max(25.0, otsu))
    changed = diff > thr
    changed_percent = 100.0 * float(changed.mean())

    regions = []
    for gy in range(3):
        for gx in range(3):
            ys, ye = gy * h // 3, (gy + 1) * h // 3
            xs, xe = gx * w // 3, (gx + 1) * w // 3
            regions.append({"name": _GRID_NAMES[gy][gx],
                            "changed_percent": 100.0 * float(changed[ys:ye, xs:xe].mean())})
    regions.sort(key=lambda r: r["changed_percent"], reverse=True)

    heat = cv2.applyColorMap(np.clip(diff * 255.0 / max(diff.max(), 1.0), 0, 255).astype(np.uint8),
                             cv2.COLORMAP_INFERNO)
    heat = cv2.cvtColor(heat, cv2.COLOR_BGR2RGB)
    alpha = np.where(changed, 0.75, 0.0)[..., None].astype(np.float32)
    overlay = (a.astype(np.float32) * (1 - alpha) + heat.astype(np.float32) * alpha).astype(np.uint8)
    return DiffResult(changed_percent, float(diff.mean()), thr, resized, normalize, regions, overlay)
