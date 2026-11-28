import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from app.image_processing.geo import geographic_pixel_size_m
from app.image_processing.loader import load_working_raster
from app.image_processing.coverage import compute_masks


def _write_tif(path, count=4, crs="EPSG:32643", res=10.0, size=128, origin=(500000, 3500000), dtype="uint16"):
    data = np.full((count, size, size), 800, dtype)
    if count >= 4:
        data[3, :, :size // 2] = 4000          # NIR high on left half
        data[0, :, :size // 2] = 600           # red low there -> NDVI high
    kw = {}
    if crs:
        kw = dict(crs=crs, transform=from_origin(origin[0], origin[1], res, res))
    with rasterio.open(path, "w", driver="GTiff", height=size, width=size, count=count, dtype=dtype, **kw) as dst:
        dst.write(data)


def test_projected_geotiff_metadata_and_area(tmp_path):
    p = tmp_path / "g.tif"
    _write_tif(p)
    wr = load_working_raster(p, 2048)
    g = wr.geo
    assert g is not None and g.epsg == 32643 and g.is_projected
    assert g.pixel_area_m2 == pytest.approx(100.0)
    assert g.bounds["right"] - g.bounds["left"] == pytest.approx(1280)
    assert wr.nir is not None
    assert any("Band 4 assumed" in n for n in wr.notes)       # assumption is disclosed


def test_decimated_read_scales_pixel_area(tmp_path):
    from app.image_processing.geo import area_km2
    p = tmp_path / "big.tif"
    _write_tif(p, size=512)
    wr = load_working_raster(p, 128)
    assert wr.scale == pytest.approx(0.25)
    assert wr.geo.transform == pytest.approx((10, 0, 500000, 0, -10, 3500000))
    assert wr.geo.working_transform == pytest.approx((40, 0, 500000, 0, -40, 3500000))
    assert (wr.geo.working_width, wr.geo.working_height) == (128, 128)
    # 128x128 working px at scale 0.25 == 512x512 native px of 100 m^2 = 26.2144 km^2
    assert area_km2(128 * 128, wr.geo.pixel_area_m2, wr.scale) == pytest.approx(26.2144, rel=1e-6)


def test_geographic_crs_pixel_size_is_approximate_but_sane(tmp_path):
    sx, sy = geographic_pixel_size_m(0.001, 0.001, 30.0)
    assert 95 < sx < 100 and 110 < sy < 112
    p = tmp_path / "ll.tif"
    _write_tif(p, crs="EPSG:4326", res=0.001, origin=(75.0, 31.0))
    g = load_working_raster(p).geo
    assert g.pixel_size_m is not None and "approx" in g.area_note.lower()


def test_tiff_without_georeferencing_has_no_area(tmp_path):
    p = tmp_path / "plain.tif"
    _write_tif(p, count=3, crs=None)
    wr = load_working_raster(p)
    assert wr.geo is None
    assert any("no georeferencing" in n.lower() for n in wr.notes)


def test_sentinel2_leading_zero_descriptions_select_correct_rgb_and_nir_bands(tmp_path):
    path = tmp_path / "sentinel.tif"
    data = np.empty((4, 32, 32), dtype=np.uint16)
    data[0] = 4000
    data[1] = 500
    data[2] = 100
    data[3] = 300
    with rasterio.open(path, "w", driver="GTiff", width=32, height=32, count=4, dtype="uint16",
                       crs="EPSG:32643", transform=from_origin(500000, 3500000, 10, 10)) as dst:
        dst.write(data)
        for index, description in enumerate(("B08 10m", "B04 10m", "B02 10m", "B03 10m"), start=1):
            dst.set_band_description(index, description)

    wr = load_working_raster(path)
    masks = compute_masks(wr.rgb, wr.valid, wr.nir, wr.red_raw, wr.green_raw)

    assert wr.nir is not None and np.all(wr.nir == 4000)
    assert wr.red_raw is not None and np.all(wr.red_raw == 500)
    assert wr.green_raw is not None and np.all(wr.green_raw == 300)
    assert masks.vegetation_method.startswith("NDVI")
    assert masks.water_method.startswith("NDWI")
    assert masks.vegetation[16, 16]


def test_near_infrared_description_is_not_mistaken_for_red(tmp_path):
    path = tmp_path / "described.tif"
    data = np.empty((4, 16, 16), dtype=np.uint16)
    data[0] = 4000
    data[1] = 500
    data[2] = 100
    data[3] = 300
    with rasterio.open(path, "w", driver="GTiff", width=16, height=16, count=4, dtype="uint16",
                       crs="EPSG:32643", transform=from_origin(500000, 3500000, 10, 10)) as dst:
        dst.write(data)
        for index, description in enumerate(("near infrared", "red", "green", "blue"), start=1):
            dst.set_band_description(index, description)

    wr = load_working_raster(path)

    assert np.all(wr.nir == 4000)
    assert np.all(wr.red_raw == 500)
    assert np.all(wr.green_raw == 100)


@pytest.mark.parametrize("mask_kind", ["nodata", "dataset"])
def test_masked_source_values_do_not_contaminate_average_resampling(tmp_path, mask_kind):
    path = tmp_path / f"masked-{mask_kind}.tif"
    data = np.full((3, 4, 4), 100, dtype=np.uint16)
    valid = np.ones((4, 4), dtype=bool)
    valid[0, 0] = False
    valid[0, 2:4] = False
    valid[2:4, 0:2] = False
    data[:, ~valid] = 65535 if mask_kind == "nodata" else 10000
    profile = dict(driver="GTiff", width=4, height=4, count=3, dtype="uint16")
    if mask_kind == "nodata":
        profile["nodata"] = 65535
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(data)
        if mask_kind == "dataset":
            dst.write_mask(valid.astype(np.uint8) * 255)

    wr = load_working_raster(path, max_px=2)

    np.testing.assert_array_equal(wr.valid, [[True, True], [False, True]])
    assert np.all(wr.rgb[wr.valid] == 0)
    assert np.all(wr.rgb[~wr.valid] == 0)


def test_palette_png_transparency_is_a_validity_mask(tmp_path, monkeypatch):
    from PIL import Image
    from app.image_processing import loader

    path = tmp_path / "palette.png"
    image = Image.new("P", (2, 2))
    image.putpalette([0, 0, 0, 220, 40, 30] + [0] * 762)
    image.putdata([0, 1, 1, 0])
    image.save(path, transparency=0)

    wr = load_working_raster(path)

    np.testing.assert_array_equal(wr.valid, [[False, True], [True, False]])
    assert np.all(wr.rgb[~wr.valid] == 0)

    monkeypatch.setattr(loader, "_PNG_PIL_MAX_PIXELS", 1)
    rasterio_wr = load_working_raster(path)
    np.testing.assert_array_equal(rasterio_wr.valid, wr.valid)
    assert rasterio_wr.rgb[0, 1].tolist() == [220, 40, 30]


def test_large_png_path_decimates_with_rasterio_and_keeps_alpha_mask(tmp_path, monkeypatch):
    from PIL import Image
    from app.image_processing import loader

    path = tmp_path / "large.png"
    rgba = np.zeros((4, 4, 4), dtype=np.uint8)
    rgba[..., :3] = (30, 120, 40)
    rgba[..., 3] = 255
    rgba[:2, :2, 3] = 0
    Image.fromarray(rgba, "RGBA").save(path)
    monkeypatch.setattr(loader, "_PNG_PIL_MAX_PIXELS", 1)

    wr = load_working_raster(path, max_px=2)

    assert wr.metadata["driver"] == "PNG"
    np.testing.assert_array_equal(wr.valid, [[False, True], [True, True]])
