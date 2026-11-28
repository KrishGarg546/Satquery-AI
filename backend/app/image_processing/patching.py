"""Overlapping patch grid planning (pure functions, no I/O)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class PatchBox:
    idx: int
    x: int
    y: int
    w: int
    h: int


def _starts(length: int, size: int, stride: int) -> list[int]:
    if length <= size:
        return [0]
    starts = list(range(0, length - size + 1, stride))
    if starts[-1] + size < length:  # make sure the far edge is covered
        starts.append(length - size)
    return starts


def plan_patches(
    width: int, height: int, patch_size: int = 256, overlap: int = 64, max_patches: int = 400
) -> tuple[list[PatchBox], int]:
    """Return (patch boxes, effective patch size).

    The patch size grows automatically when the grid would exceed ``max_patches``
    so memory and embedding time stay bounded on large images.
    """
    if width <= 0 or height <= 0:
        raise ValueError("image dimensions must be positive")
    if not 0 <= overlap < patch_size:
        raise ValueError("overlap must satisfy 0 <= overlap < patch_size")

    size = patch_size
    while True:
        stride = max(1, size - int(overlap * size / patch_size))
        xs, ys = _starts(width, size, stride), _starts(height, size, stride)
        if len(xs) * len(ys) <= max_patches or size >= max(width, height):
            break
        size = int(size * 1.25)

    boxes: list[PatchBox] = []
    for y in ys:
        for x in xs:
            boxes.append(PatchBox(len(boxes), x, y, min(size, width - x), min(size, height - y)))
    return boxes, size


def filter_patches_by_valid_fraction(
    boxes: list[PatchBox], valid: np.ndarray, min_valid_fraction: float = 0.5
) -> tuple[list[PatchBox], list[float]]:
    if valid.ndim != 2:
        raise ValueError("valid mask must be a 2D array")
    if not 0.0 <= min_valid_fraction <= 1.0:
        raise ValueError("min_valid_fraction must be between 0 and 1")

    cumulative = valid.astype(np.uint32).cumsum(axis=0, dtype=np.uint32).cumsum(axis=1, dtype=np.uint32)
    integral = np.pad(cumulative, ((1, 0), (1, 0)))
    kept: list[PatchBox] = []
    fractions: list[float] = []
    height, width = valid.shape
    for box in boxes:
        if box.x < 0 or box.y < 0 or box.x + box.w > width or box.y + box.h > height:
            raise ValueError("patch box lies outside the valid mask")
        bottom_right = int(integral[box.y + box.h, box.x + box.w])
        top_right = int(integral[box.y, box.x + box.w])
        bottom_left = int(integral[box.y + box.h, box.x])
        top_left = int(integral[box.y, box.x])
        valid_pixels = bottom_right - top_right - bottom_left + top_left
        fraction = float(valid_pixels) / (box.w * box.h)
        if fraction >= min_valid_fraction:
            kept.append(PatchBox(len(kept), box.x, box.y, box.w, box.h))
            fractions.append(fraction)
    return kept, fractions
