"""Zero-shot land-cover classification of patches with CLIP text prompts.

Model *estimate*, patch-level (not per pixel). Areas are computed by painting patch labels onto
a coarse canvas; overlapping patches are resolved by paint order, so fractions are approximate.
"""
from __future__ import annotations

import numpy as np

CLASSES: list[dict] = [
    {"name": "forest", "group": "vegetation", "color": (46, 125, 50),
     "prompt": "a satellite image of dense forest and trees"},
    {"name": "cropland", "group": "vegetation", "color": (156, 204, 101),
     "prompt": "a satellite image of agricultural cropland fields"},
    {"name": "grassland", "group": "vegetation", "color": (197, 225, 165),
     "prompt": "a satellite image of grassland, pasture or meadow"},
    {"name": "residential", "group": "built-up", "color": (255, 167, 38),
     "prompt": "a satellite image of residential houses and suburban buildings"},
    {"name": "dense urban", "group": "built-up", "color": (239, 83, 80),
     "prompt": "a satellite image of a dense city with many buildings"},
    {"name": "industrial", "group": "built-up", "color": (171, 71, 188),
     "prompt": "a satellite image of an industrial area with large warehouses"},
    {"name": "road network", "group": "built-up", "color": (158, 158, 158),
     "prompt": "a satellite image of a highway or road network"},
    {"name": "river", "group": "water", "color": (66, 165, 245),
     "prompt": "a satellite image of a river"},
    {"name": "lake or sea", "group": "water", "color": (21, 101, 192),
     "prompt": "a satellite image of a lake or sea"},
    {"name": "bare land", "group": "bare", "color": (188, 170, 164),
     "prompt": "a satellite image of bare soil, desert or barren land"},
]
NAMES = [c["name"] for c in CLASSES]
LABEL_DOWNSCALE = 4


def classify_patches(embedder, patch_embs: np.ndarray, temperature: float = 100.0) -> np.ndarray:
    """Softmax over class prompts -> (N, C) probabilities (CLIP's own logit scale is 100)."""
    text = embedder.embed_texts([c["prompt"] for c in CLASSES])
    logits = temperature * patch_embs @ text.T
    logits -= logits.max(axis=1, keepdims=True)
    p = np.exp(logits)
    return p / p.sum(axis=1, keepdims=True)


def paint_label_map(boxes, labels: list[int], width: int, height: int) -> np.ndarray:
    """Coarse (H/4, W/4) uint8 map; 0 = unpainted, class index + 1 otherwise."""
    d = LABEL_DOWNSCALE
    canvas = np.zeros((max(1, height // d), max(1, width // d)), np.uint8)
    for box, lab in zip(boxes, labels):
        canvas[box.y // d:(box.y + box.h + d - 1) // d, box.x // d:(box.x + box.w + d - 1) // d] = lab + 1
    return canvas


def summarize(label_map: np.ndarray, patch_labels: list[int]) -> dict:
    painted = int((label_map > 0).sum()) or 1
    classes = []
    for i, c in enumerate(CLASSES):
        area = int((label_map == i + 1).sum())
        classes.append({"name": c["name"], "group": c["group"], "color": "#%02x%02x%02x" % c["color"],
                        "percent": 100.0 * area / painted, "patches": int(sum(1 for l in patch_labels if l == i))})
    classes.sort(key=lambda x: x["percent"], reverse=True)
    groups: dict[str, float] = {}
    for c in classes:
        groups[c["group"]] = groups.get(c["group"], 0.0) + c["percent"]
    return {"classes": classes, "groups": groups,
            "method": "CLIP zero-shot patch labels painted to an approximate map; model estimates, not measured land-cover area"}
