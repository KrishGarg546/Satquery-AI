"""Procedurally generated *synthetic* sample scenes with known ground truth.

They are NOT real satellite imagery. They exist so the full pipeline can be demonstrated and
tested offline, and so coverage measurements can be verified against known fractions.
Drop real imagery (e.g. Sentinel-2 / NAIP / EuroSAT crops) into ``data/samples`` to list it too.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import cv2
import numpy as np

from app.core.config import Settings

log = logging.getLogger(__name__)

SYNTHETIC_NOTE = "Synthetic test scene (procedurally generated, not real satellite imagery)."


def make_scene(variant: str = "a", size: int = 1024, seed: int = 7) -> tuple[np.ndarray, dict]:
    rng = np.random.default_rng(seed)
    S = size
    img = np.zeros((S, S, 3), np.uint8)
    veg = np.zeros((S, S), bool)
    water = np.zeros((S, S), bool)
    urban = np.zeros((S, S), bool)

    greens = [(80, 150, 70), (110, 170, 80), (140, 190, 100)]
    soils = [(190, 170, 120), (150, 120, 85), (175, 150, 100)]
    cell = S // 8
    for gy in range(8):
        for gx in range(8):
            is_green = rng.random() < 0.55
            col = greens[rng.integers(len(greens))] if is_green else soils[rng.integers(len(soils))]
            ys, xs = gy * cell, gx * cell
            img[ys:ys + cell, xs:xs + cell] = col
            veg[ys:ys + cell, xs:xs + cell] = is_green
            # crop rows
            for k in range(0, cell, 8):
                img[ys + k:ys + k + 2, xs:xs + cell] = np.clip(np.array(col) * 0.88, 0, 255)

    def blob(mask_img, color, center, axes, angle=0):
        m = np.zeros((S, S), np.uint8)
        cv2.ellipse(m, center, axes, angle, 0, 360, 1, -1)
        m = m.astype(bool)
        img[m] = color
        return m

    # forest (top-right); variant b clears part of it
    forest = blob(img, (35, 85, 40), (int(S * .78), int(S * .2)), (int(S * .17), int(S * .13)), 20)
    veg |= forest
    if variant == "b":
        cleared = blob(img, (172, 150, 118), (int(S * .72), int(S * .24)), (int(S * .10), int(S * .07)), 20)
        veg &= ~cleared

    # river
    pts = np.array([[0, int(S * .55)], [int(S * .25), int(S * .48)], [int(S * .5), int(S * .6)],
                    [int(S * .75), int(S * .5)], [S - 1, int(S * .58)]], np.int32)
    rv = np.zeros((S, S), np.uint8)
    cv2.polylines(rv, [pts], False, 1, thickness=int(S * .028))
    rv = rv.astype(bool)
    img[rv] = (45, 95, 150)
    water |= rv
    veg &= ~rv

    # lake (bottom-left)
    lake = blob(img, (40, 90, 140), (int(S * .2), int(S * .82)), (int(S * .1), int(S * .07)), 0)
    water |= lake
    veg &= ~lake

    # urban block (bottom-right); variant b is larger
    ub = int(S * (0.42 if variant == "b" else 0.34))
    x0, y0 = S - ub - 8, S - ub - 8
    img[y0:y0 + ub, x0:x0 + ub] = (120, 120, 122)
    urban[y0:y0 + ub, x0:x0 + ub] = True
    veg[y0:y0 + ub, x0:x0 + ub] = False
    water[y0:y0 + ub, x0:x0 + ub] = False
    block = 64
    for by in range(y0 + 8, y0 + ub - block + 1, block):
        for bx in range(x0 + 8, x0 + ub - block + 1, block):
            for _ in range(4):
                w, h = int(rng.integers(14, 26)), int(rng.integers(14, 26))
                px = bx + int(rng.integers(0, block - w - 8))
                py = by + int(rng.integers(0, block - h - 8))
                c = int(rng.integers(170, 215))
                cv2.rectangle(img, (px, py), (px + w, py + h), (c, c - 8, c - 25), -1)

    # texture + sensor noise
    noise = rng.normal(0, 5, img.shape)
    img = np.clip(img.astype(np.float32) + noise, 0, 255).astype(np.uint8)
    img = cv2.GaussianBlur(img, (3, 3), 0)

    gt = {
        "vegetation_percent": 100.0 * float(veg.mean()),
        "water_percent": 100.0 * float(water.mean()),
        "urban_percent": 100.0 * float(urban.mean()),
    }
    return img, gt


def ensure_samples(settings: Settings) -> list[dict]:
    """Create the two synthetic scenes on first run; return the manifest."""
    folder = settings.path("samples")
    folder.mkdir(parents=True, exist_ok=True)
    manifest_path = folder / "manifest.json"
    manifest: dict = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    for variant, name in (("a", "synthetic_scene_a.png"), ("b", "synthetic_scene_b.png")):
        p = folder / name
        if not p.exists():
            img, gt = make_scene(variant)
            cv2.imwrite(str(p), cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
            manifest[name] = {"description": SYNTHETIC_NOTE
                              + (" Variant B: larger urban area and a cleared patch of forest relative to A."
                                 if variant == "b" else " Farmland, forest, a river, a lake and a built-up block."),
                              "synthetic": True, "ground_truth": gt}
            log.info("generated sample %s", name)
    manifest_path.write_text(json.dumps(manifest, indent=2))
    return list_samples(settings)


def list_samples(settings: Settings) -> list[dict]:
    folder = settings.path("samples")
    mp = folder / "manifest.json"
    manifest = json.loads(mp.read_text()) if mp.exists() else {}
    out = []
    for p in sorted(folder.iterdir()):
        if p.suffix.lower() in settings.allowed_extensions:
            info = manifest.get(p.name, {})
            out.append({"name": p.name, "size": p.stat().st_size,
                        "description": info.get("description", "User-provided sample image."),
                        "synthetic": bool(info.get("synthetic", False))})
    return out
