import pytest
import numpy as np

from app.image_processing.patching import PatchBox, filter_patches_by_valid_fraction, plan_patches


def test_grid_covers_every_pixel_with_overlap():
    boxes, size = plan_patches(1000, 700, 256, 64, 400)
    assert size == 256
    import numpy as np
    cover = np.zeros((700, 1000), bool)
    for b in boxes:
        assert b.x >= 0 and b.y >= 0 and b.x + b.w <= 1000 and b.y + b.h <= 700
        cover[b.y:b.y + b.h, b.x:b.x + b.w] = True
    assert cover.all()
    xs = sorted({b.x for b in boxes})
    assert xs[1] - xs[0] == 192  # stride = size - overlap


def test_small_image_is_single_patch():
    boxes, _ = plan_patches(100, 80)
    assert len(boxes) == 1 and (boxes[0].w, boxes[0].h) == (100, 80)


def test_patch_size_grows_to_respect_cap():
    boxes, size = plan_patches(8000, 8000, 256, 64, 100)
    assert len(boxes) <= 100 and size > 256


def test_invalid_args():
    with pytest.raises(ValueError):
        plan_patches(0, 10)
    with pytest.raises(ValueError):
        plan_patches(100, 100, 64, 64)


def test_filter_drops_mostly_invalid_patches_and_reindexes_kept_boxes():
    valid = np.zeros((4, 8), dtype=bool)
    valid[:, :4] = True
    boxes = [PatchBox(4, 0, 0, 4, 4), PatchBox(5, 4, 0, 4, 4), PatchBox(6, 0, 0, 8, 4)]

    kept, fractions = filter_patches_by_valid_fraction(boxes, valid, 0.5)

    assert [box.idx for box in kept] == [0, 1]
    assert [(box.x, box.w) for box in kept] == [(0, 4), (0, 8)]
    assert fractions == [1.0, 0.5]


def test_filter_rejects_invalid_threshold_or_mask_shape():
    with pytest.raises(ValueError):
        filter_patches_by_valid_fraction([], np.ones((2, 2)), 1.1)
    with pytest.raises(ValueError):
        filter_patches_by_valid_fraction([], np.ones(2))
