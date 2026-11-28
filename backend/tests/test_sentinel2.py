import io
import zipfile
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from app.image_processing.coverage import compute_masks
from app.image_processing.loader import load_working_raster


def _metadata_xml():
    return b"""<Level2A_User_Product>
      <PRODUCT_URI>synthetic-safe</PRODUCT_URI>
      <Product_Image_Characteristics>
        <Special_Values><SPECIAL_VALUE_TEXT>NODATA</SPECIAL_VALUE_TEXT><SPECIAL_VALUE_INDEX>0</SPECIAL_VALUE_INDEX></Special_Values>
        <Special_Values><SPECIAL_VALUE_TEXT>SATURATED</SPECIAL_VALUE_TEXT><SPECIAL_VALUE_INDEX>32767</SPECIAL_VALUE_INDEX></Special_Values>
        <QUANTIFICATION_VALUES_LIST><BOA_QUANTIFICATION_VALUE>10000</BOA_QUANTIFICATION_VALUE></QUANTIFICATION_VALUES_LIST>
        <BOA_ADD_OFFSET_VALUES_LIST>
          <BOA_ADD_OFFSET band_id="1">-1000</BOA_ADD_OFFSET>
          <BOA_ADD_OFFSET band_id="2">-1000</BOA_ADD_OFFSET>
          <BOA_ADD_OFFSET band_id="3">-1000</BOA_ADD_OFFSET>
          <BOA_ADD_OFFSET band_id="7">-1000</BOA_ADD_OFFSET>
        </BOA_ADD_OFFSET_VALUES_LIST>
        <Spectral_Information_List>
          <Spectral_Information bandId="1" physicalBand="B2" />
          <Spectral_Information bandId="2" physicalBand="B3" />
          <Spectral_Information bandId="3" physicalBand="B4" />
          <Spectral_Information bandId="7" physicalBand="B8" />
        </Spectral_Information_List>
      </Product_Image_Characteristics>
    </Level2A_User_Product>"""


def _band_bytes(value):
    stream = io.BytesIO()
    data = np.full((16, 16), value, dtype=np.uint16)
    data[8:, :] = 0
    with rasterio.open(stream, "w", driver="GTiff", width=16, height=16, count=1,
                       dtype="uint16", crs="EPSG:32643",
                       transform=from_origin(600000, 3400020, 10, 10)) as dst:
        dst.write(data, 1)
    return stream.getvalue()


def _write_safe(root: Path):
    granule = root / "GRANULE" / "G001" / "IMG_DATA" / "R10m"
    granule.mkdir(parents=True)
    (root / "MTD_MSIL2A.xml").write_bytes(_metadata_xml())
    values = {"B02": 1000, "B03": 2000, "B04": 3000, "B08": 5000}
    files = [("S2TEST.SAFE/MTD_MSIL2A.xml", _metadata_xml())]
    for band, value in values.items():
        name = f"T43RFP_20261109T053031_{band}_10m.jp2"
        path = granule / name
        path.write_bytes(_band_bytes(value))
        files.append((f"S2TEST.SAFE/GRANULE/G001/IMG_DATA/R10m/{name}", path.read_bytes()))
    return files


def test_safe_vrt_applies_boa_radiometry_masks_nodata_and_keeps_georeferencing(tmp_path):
    safe = tmp_path / "S2TEST.SAFE"
    _write_safe(safe)

    working = load_working_raster(safe, max_px=8)
    roles = working.metadata["band_roles"]
    masks = compute_masks(working.rgb, working.valid, working.nir, working.red_raw, working.green_raw,
                          red_name=roles["red"], green_name=roles["green"], nir_name=roles["nir"])

    assert working.metadata["format"] == "sentinel2-safe"
    assert working.geo.band_descriptions == ["B02", "B03", "B04", "B08"]
    assert roles == {"red": "B04", "green": "B03", "blue": "B02", "nir": "B08"}
    assert working.metadata["nodata_value"] == 0
    np.testing.assert_array_equal(working.valid, np.vstack([np.ones((4, 8), bool), np.zeros((4, 8), bool)]))
    np.testing.assert_allclose(working.red_raw[working.valid], 0.2)
    np.testing.assert_allclose(working.green_raw[working.valid], 0.1, atol=1e-7)
    np.testing.assert_allclose(working.nir[working.valid], 0.4, atol=1e-7)
    assert masks.vegetation_method == "NDVI > 0.3 (B08 vs B04)"
    assert working.geo.crs == "EPSG:32643"
    assert working.geo.transform == (10, 0, 600000, 0, -10, 3400020)


def test_safe_folder_upload_processes_required_bands_as_one_image(client):
    from tempfile import TemporaryDirectory

    with TemporaryDirectory() as temp_dir:
        files = _write_safe(Path(temp_dir) / "S2TEST.SAFE")
        upload_files = [
            ("files", (name, content, "application/octet-stream"))
            for name, content in files
        ]
        response = client.post("/api/images/sentinel2-safe", files=upload_files)

    assert response.status_code == 201, response.text
    image = client.get(f"/api/images/{response.json()['id']}").json()
    assert image["status"] == "ready"
    assert image["file_format"] == "sentinel2-safe"
    assert image["band_count"] == 4
    assert image["metadata"]["band_roles"]["red"] == "B04"
    assert image["metadata"]["band_roles"]["nir"] == "B08"
    assert image["coverage"]["vegetation"]["method"] == "NDVI > 0.3 (B08 vs B04)"
    assert image["geo"]["crs"] == "EPSG:32643"
    raster_urls = image["metadata"]["derived_rasters"]

    rgb_response = client.get(raster_urls["rgb"])
    ndvi_response = client.get(raster_urls["ndvi"])
    assert rgb_response.status_code == ndvi_response.status_code == 200
    with rasterio.io.MemoryFile(rgb_response.content) as mem, mem.open() as rgb:
        assert (rgb.width, rgb.height, rgb.count) == (16, 16, 3)
        assert rgb.crs.to_epsg() == 32643
        assert rgb.transform == from_origin(600000, 3400020, 10, 10)
        assert rgb.descriptions == ("B04 red", "B03 green", "B02 blue")
        assert [rgb.colorinterp[i].name for i in range(3)] == ["red", "green", "blue"]
        np.testing.assert_array_equal(rgb.read([1, 2, 3])[:, 0, 0], [3000, 2000, 1000])
        assert rgb.dataset_mask()[0, 0] == 255 and rgb.dataset_mask()[12, 0] == 0
    with rasterio.io.MemoryFile(ndvi_response.content) as mem, mem.open() as ndvi:
        assert (ndvi.width, ndvi.height, ndvi.count) == (16, 16, 1)
        assert ndvi.crs.to_epsg() == 32643
        assert ndvi.transform == from_origin(600000, 3400020, 10, 10)
        assert ndvi.descriptions == ("NDVI (B08 vs B04)",)
        assert ndvi.nodata == -9999.0
        assert ndvi.read(1)[0, 0] == pytest.approx(1 / 3, abs=1e-6)
        assert ndvi.read(1)[12, 0] == ndvi.nodata
        assert ndvi.dataset_mask()[0, 0] == 255 and ndvi.dataset_mask()[12, 0] == 0


def test_safe_zip_upload_processes_and_exports_georeferenced_rasters(client, tmp_path):
    safe_files = _write_safe(tmp_path / "S2TEST.SAFE")
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for relative_path, content in safe_files:
            zf.writestr(relative_path, content)
    response = client.post("/api/images/sentinel2-safe/zip",
                           files={"file": ("S2TEST.zip", archive.getvalue(), "application/zip")})

    assert response.status_code == 201, response.text
    image = client.get(f"/api/images/{response.json()['id']}").json()
    assert image["status"] == "ready"
    assert image["file_format"] == "sentinel2-safe"
    assert image["metadata"]["band_roles"] == {"red": "B04", "green": "B03", "blue": "B02", "nir": "B08"}
    assert client.get(image["metadata"]["derived_rasters"]["rgb"]).status_code == 200
    assert client.get(image["metadata"]["derived_rasters"]["ndvi"]).status_code == 200


def test_safe_zip_rejects_unsafe_member_paths(client):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("../MTD_MSIL2A.xml", _metadata_xml())
    response = client.post("/api/images/sentinel2-safe/zip",
                           files={"file": ("unsafe.zip", archive.getvalue(), "application/zip")})

    assert response.status_code == 422
    assert "unsafe file path" in response.json()["error"]["message"].lower()
