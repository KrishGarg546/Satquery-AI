import numpy as np

from app.image_processing import coverage as cov
from app.image_processing.diff import visual_difference
from app.services.samples import make_scene


def test_rgb_coverage_matches_synthetic_ground_truth():
    for variant in "ab":
        img, gt = make_scene(variant)
        valid = np.ones(img.shape[:2], bool)
        m = cov.compute_masks(img, valid)
        veg = cov.coverage_stats(m.vegetation, valid)["percent"]
        wat = cov.coverage_stats(m.water, valid)["percent"]
        assert abs(veg - gt["vegetation_percent"]) < 4.0
        assert abs(wat - gt["water_percent"]) < 3.0
        assert not (m.vegetation & m.water).any()


def test_ndvi_path_used_when_nir_present():
    rgb = np.full((64, 64, 3), 120, np.uint8)
    red = np.full((64, 64), 40, np.float32)
    nir = np.full((64, 64), 40, np.float32)
    nir[:, :32] = 200            # left half: strong NIR -> vegetation
    green = np.full((64, 64), 60, np.float32)
    valid = np.ones((64, 64), bool)
    m = cov.compute_masks(rgb, valid, nir, red, green)
    assert "NDVI" in m.vegetation_method and "NDWI" in m.water_method
    assert abs(cov.coverage_stats(m.vegetation, valid)["percent"] - 50.0) < 2.0


def test_spectral_indices_ignore_negative_reflectance():
    rgb = np.full((8, 8, 3), 120, np.uint8)
    valid = np.ones((8, 8), bool)
    nir = np.full((8, 8), 0.2, np.float32)
    red = np.full((8, 8), -0.01, np.float32)
    green = np.full((8, 8), -0.02, np.float32)

    masks = cov.compute_masks(rgb, valid, nir, red, green)

    assert not masks.vegetation.any()
    assert not masks.water.any()


def test_invalid_pixels_are_excluded_from_denominator():
    img, _ = make_scene("a", size=256)
    valid = np.ones(img.shape[:2], bool)
    valid[:, 128:] = False
    stats = cov.coverage_stats(cov.compute_masks(img, valid).vegetation, valid)
    assert stats["valid_pixels"] == 256 * 128


def test_visual_difference_detects_changed_block():
    a, _ = make_scene("a", size=384)
    b = a.copy()
    b[:100, :100] = (255, 0, 255)
    d = visual_difference(a, b)
    assert 4.0 < d.changed_percent < 12.0
    assert d.regions[0]["name"] == "top-left"
    same = visual_difference(a, a.copy())
    assert same.changed_percent == 0.0
