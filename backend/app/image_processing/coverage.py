"""Pixel-based vegetation / water coverage.

These are *computed measurements* (deterministic pixel arithmetic) but the class rules are
heuristics: RGB colour indices for plain imagery, NDVI/NDWI when a NIR band is available.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

EXG_THRESHOLD = 0.06
NDVI_THRESHOLD = 0.30
NDWI_THRESHOLD = 0.05


@dataclass
class MaskResult:
    vegetation: np.ndarray  # bool (H, W)
    water: np.ndarray       # bool (H, W)
    vegetation_method: str
    water_method: str


def vegetation_mask_rgb(rgb: np.ndarray) -> np.ndarray:
    """Excess-Green index on chromatic coordinates + green dominance + saturation guard."""
    f = rgb.astype(np.float32) + 1e-3
    s = f.sum(axis=2)
    rn, gn, bn = f[..., 0] / s, f[..., 1] / s, f[..., 2] / s
    exg = 2 * gn - rn - bn
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    return (exg > EXG_THRESHOLD) & (gn > rn) & (gn > bn) & (hsv[..., 1] > 30) & (hsv[..., 2] > 25)


def water_mask_rgb(rgb: np.ndarray, vegetation: np.ndarray | None = None) -> np.ndarray:
    """Blue-dominant / dark blue-teal pixels. Misses muddy (brown) water; confuses some shadows."""
    f = rgb.astype(np.float32)
    r, g, b = f[..., 0], f[..., 1], f[..., 2]
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    blueish = (b >= g * 0.95) & (b > r * 1.08) & (v < 190)
    dark_teal = (h >= 80) & (h <= 135) & (s > 40) & (v < 120)
    mask = blueish | dark_teal
    if vegetation is not None:
        mask &= ~vegetation
    return mask


def _clean(mask: np.ndarray, valid: np.ndarray) -> np.ndarray:
    m = (mask & valid).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    return m.astype(bool) & valid


def compute_masks(rgb, valid, nir=None, red_raw=None, green_raw=None,
                  red_name=None, green_name=None, nir_name=None) -> MaskResult:
    eps = 1e-6
    if nir is not None and red_raw is not None:
        denominator = nir + red_raw
        ndvi_valid = valid & (nir >= 0) & (red_raw >= 0) & (denominator > eps)
        ndvi = np.zeros_like(nir, dtype=np.float32)
        np.divide(nir - red_raw, denominator, out=ndvi, where=ndvi_valid)
        veg = _clean(ndvi > NDVI_THRESHOLD, ndvi_valid)
        veg_method = f"NDVI > {NDVI_THRESHOLD} ({nir_name or 'NIR'} vs {red_name or 'red'})"
    else:
        veg = _clean(vegetation_mask_rgb(rgb), valid)
        veg_method = f"Excess-Green (ExG > {EXG_THRESHOLD}) RGB heuristic"

    if nir is not None and green_raw is not None:
        denominator = green_raw + nir
        ndwi_valid = valid & (green_raw >= 0) & (nir >= 0) & (denominator > eps)
        ndwi = np.zeros_like(nir, dtype=np.float32)
        np.divide(green_raw - nir, denominator, out=ndwi, where=ndwi_valid)
        water = _clean((ndwi > NDWI_THRESHOLD) & ~veg, ndwi_valid)
        water_method = f"NDWI > {NDWI_THRESHOLD} ({green_name or 'green'} vs {nir_name or 'NIR'})"
    else:
        water = _clean(water_mask_rgb(rgb, veg), valid)
        water_method = "Blue-dominance RGB heuristic (no NIR/SWIR band)"
    return MaskResult(veg, water, veg_method, water_method)


def coverage_stats(mask: np.ndarray, valid: np.ndarray) -> dict:
    valid_px = int(valid.sum())
    px = int((mask & valid).sum())
    return {"pixels": px, "valid_pixels": valid_px, "percent": (100.0 * px / valid_px) if valid_px else 0.0}
