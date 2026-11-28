"""Build a lightweight VRT stack from Sentinel-2 L2A SAFE 10 m bands."""
from __future__ import annotations

import os
import re
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import ColorInterp
from rasterio.windows import Window

from app.core.errors import ValidationFailed

BANDS = ("B02", "B03", "B04", "B08")
_PHYSICAL_BANDS = {"B02": "B2", "B03": "B3", "B04": "B4", "B08": "B8"}
_GDAL_TYPES = {
    "uint8": "Byte", "uint16": "UInt16", "int16": "Int16", "uint32": "UInt32",
    "int32": "Int32", "float32": "Float32", "float64": "Float64",
}


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child_text(element: ET.Element, name: str) -> str | None:
    for child in element:
        if _local_name(child.tag) == name:
            return child.text
    return None


def _metadata(xml_path: Path) -> dict:
    try:
        root = ET.parse(xml_path).getroot()
    except (OSError, ET.ParseError) as exc:
        raise ValidationFailed(f"Sentinel-2 product metadata could not be read: {exc}") from exc

    special_values: dict[str, int] = {}
    band_ids: dict[str, int] = {}
    offsets: dict[int, float] = {}
    quantification = None
    product_id = None
    for element in root.iter():
        name = _local_name(element.tag)
        if name == "Special_Values":
            text = _child_text(element, "SPECIAL_VALUE_TEXT")
            value = _child_text(element, "SPECIAL_VALUE_INDEX")
            if text and value:
                special_values[text.strip().upper()] = int(float(value))
        elif name == "Spectral_Information":
            physical = element.attrib.get("physicalBand", "").upper()
            match = re.fullmatch(r"B0*(\d+)(A?)", physical)
            if match and element.attrib.get("bandId") is not None:
                band_ids[f"B{int(match.group(1))}{match.group(2)}"] = int(element.attrib["bandId"])
        elif name == "BOA_ADD_OFFSET":
            if element.attrib.get("band_id") is not None and element.text:
                offsets[int(element.attrib["band_id"])] = float(element.text)
        elif name == "BOA_QUANTIFICATION_VALUE" and element.text:
            quantification = float(element.text)
        elif name == "PRODUCT_URI" and element.text:
            product_id = element.text.strip()

    if "NODATA" not in special_values:
        raise ValidationFailed("Sentinel-2 SAFE metadata does not declare its NoData value.")
    if not quantification or quantification <= 0:
        raise ValidationFailed("Sentinel-2 SAFE metadata has no valid BOA quantification value.")
    band_offsets = {}
    for band in BANDS:
        physical = _PHYSICAL_BANDS[band]
        band_id = band_ids.get(physical)
        if band_id is None:
            raise ValidationFailed(f"Sentinel-2 SAFE metadata has no spectral entry for {band}.")
        band_offsets[band] = offsets.get(band_id, 0.0)
    return {
        "nodata": special_values["NODATA"],
        "saturated": special_values.get("SATURATED"),
        "quantification": quantification,
        "offsets": band_offsets,
        "product_id": product_id or xml_path.parent.name,
    }


def _band_paths(safe_root: Path) -> dict[str, Path]:
    found: dict[str, list[Path]] = {band: [] for band in BANDS}
    for path in safe_root.rglob("*"):
        if not path.is_file() or path.suffix.lower() != ".jp2":
            continue
        if not any(part.lower() == "r10m" for part in path.parts):
            continue
        match = re.search(r"_(B02|B03|B04|B08)_10m\.jp2$", path.name, re.IGNORECASE)
        if match:
            found[match.group(1).upper()].append(path)
    for band, paths in found.items():
        if len(paths) != 1:
            raise ValidationFailed(f"SAFE upload must contain exactly one R10m {band} JP2 file; found {len(paths)}.")
    parents = {path.parent for paths in found.values() for path in paths}
    if len(parents) != 1:
        raise ValidationFailed("The four Sentinel-2 R10m bands must come from the same granule.")
    return {band: paths[0] for band, paths in found.items()}


def build_sentinel2_vrt(safe_root: Path, vrt_path: Path) -> dict:
    """Validate a SAFE band set and write a small VRT that retains its source JP2 files."""
    xml_path = safe_root / "MTD_MSIL2A.xml"
    if not xml_path.is_file():
        raise ValidationFailed("Choose the Sentinel-2 SAFE product folder so MTD_MSIL2A.xml is included.")
    metadata = _metadata(xml_path)
    sources = _band_paths(safe_root)

    with rasterio.open(sources["B02"]) as reference:
        if reference.count != 1 or reference.crs is None:
            raise ValidationFailed("Sentinel-2 R10m JP2 bands must be single-band rasters with a CRS.")
        width, height = reference.width, reference.height
        transform, crs, dtype = reference.transform, reference.crs, reference.dtypes[0]
        for band in BANDS[1:]:
            with rasterio.open(sources[band]) as src:
                if (src.count != 1 or src.width != width or src.height != height
                        or src.crs != crs or src.transform != transform or src.dtypes[0] != dtype):
                    raise ValidationFailed(f"Sentinel-2 {band} is not aligned with B02 on the R10m grid.")

    gdal_type = _GDAL_TYPES.get(dtype)
    if not gdal_type:
        raise ValidationFailed(f"Unsupported Sentinel-2 sample type: {dtype}.")
    vrt_path.parent.mkdir(parents=True, exist_ok=True)
    dataset = ET.Element("VRTDataset", rasterXSize=str(width), rasterYSize=str(height))
    ET.SubElement(dataset, "SRS").text = crs.to_wkt()
    ET.SubElement(dataset, "GeoTransform").text = ",".join(
        format(value, ".15g") for value in transform.to_gdal()
    )
    tags = {
        "SENTINEL2_SAFE": "YES",
        "PRODUCT_ID": metadata["product_id"],
        "NODATA_DN": str(metadata["nodata"]),
        "SATURATED_DN": "" if metadata["saturated"] is None else str(metadata["saturated"]),
        "BOA_QUANTIFICATION_VALUE": str(metadata["quantification"]),
    }
    metadata_node = ET.SubElement(dataset, "Metadata")
    for key, value in tags.items():
        ET.SubElement(metadata_node, "MDI", key=key).text = value

    color_interpretations = {"B02": "Blue", "B03": "Green", "B04": "Red", "B08": "Undefined"}
    for index, band in enumerate(BANDS, start=1):
        source_path = sources[band]
        offset = metadata["offsets"][band] / metadata["quantification"]
        scale = 1.0 / metadata["quantification"]
        vrt_band = ET.SubElement(dataset, "VRTRasterBand", dataType=gdal_type, band=str(index))
        ET.SubElement(vrt_band, "Description").text = band
        ET.SubElement(vrt_band, "ColorInterp").text = color_interpretations[band]
        ET.SubElement(vrt_band, "NoDataValue").text = str(metadata["nodata"])
        ET.SubElement(vrt_band, "Offset").text = format(offset, ".15g")
        ET.SubElement(vrt_band, "Scale").text = format(scale, ".15g")
        simple_source = ET.SubElement(vrt_band, "SimpleSource")
        ET.SubElement(simple_source, "SourceFilename", relativeToVRT="1").text = os.path.relpath(
            source_path.resolve(), vrt_path.parent.resolve()
        )
        ET.SubElement(simple_source, "SourceBand").text = "1"
        for rect in ("SrcRect", "DstRect"):
            ET.SubElement(simple_source, rect, xOff="0", yOff="0", xSize=str(width), ySize=str(height))

    ET.indent(dataset, space="  ")
    ET.ElementTree(dataset).write(vrt_path, encoding="utf-8", xml_declaration=True)
    return metadata


def write_sentinel2_exports(safe_root: Path, rgb_path: Path, ndvi_path: Path,
                            tile_size: int = 512) -> None:
    """Write native-grid, georeferenced RGB (B04/B03/B02) and NDVI GeoTIFFs.

    Source windows are processed in small tiles to keep peak memory independent
    of the 10 m product dimensions. RGB values remain source DN with scale and
    offset metadata; NDVI is float32 surface reflectance with NoData masked.
    """
    metadata = _metadata(safe_root / "MTD_MSIL2A.xml")
    sources = _band_paths(safe_root)
    rgb_path.parent.mkdir(parents=True, exist_ok=True)
    ndvi_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="satquery-sentinel2-export-") as temp_dir:
        vrt = Path(temp_dir) / "sentinel2.vrt"
        build_sentinel2_vrt(safe_root, vrt)
        with rasterio.open(vrt) as src:
            width, height = src.width, src.height
            common = {
                "driver": "GTiff", "width": width, "height": height,
                "crs": src.crs, "transform": src.transform,
                "tiled": True, "blockxsize": tile_size, "blockysize": tile_size,
                "compress": "deflate", "BIGTIFF": "IF_SAFER",
            }
            rgb_profile = {**common, "count": 3, "dtype": "uint16",
                           "nodata": metadata["nodata"], "predictor": 2,
                           "interleave": "pixel"}
            ndvi_profile = {**common, "count": 1, "dtype": "float32",
                            "nodata": -9999.0, "predictor": 3}
            with rasterio.Env(GDAL_TIFF_INTERNAL_MASK=True):
                with rasterio.open(rgb_path, "w", **rgb_profile) as rgb_out, \
                        rasterio.open(ndvi_path, "w", **ndvi_profile) as ndvi_out:
                    rgb_out.set_band_description(1, "B04 red")
                    rgb_out.set_band_description(2, "B03 green")
                    rgb_out.set_band_description(3, "B02 blue")
                    rgb_out.colorinterp = (ColorInterp.red, ColorInterp.green, ColorInterp.blue)
                    rgb_out.scales = tuple(src.scales[index - 1] for index in (3, 2, 1))
                    rgb_out.offsets = tuple(src.offsets[index - 1] for index in (3, 2, 1))
                    rgb_out.update_tags(
                        COMPOSITE="B04/B03/B02 natural-colour source bands",
                        VALUE_ENCODING="Sentinel-2 DN; use per-band scale/offset metadata for BOA reflectance",
                        SOURCE_PRODUCT=metadata["product_id"],
                    )
                    ndvi_out.set_band_description(1, "NDVI (B08 vs B04)")
                    ndvi_out.update_tags(
                        INDEX="NDVI", NIR_BAND="B08", RED_BAND="B04",
                        FORMULA="(B08_reflectance - B04_reflectance) / (B08_reflectance + B04_reflectance)",
                        SOURCE_PRODUCT=metadata["product_id"],
                        NODATA_HANDLING="NoData and negative reflectance excluded",
                    )

                    for row in range(0, height, tile_size):
                        for col in range(0, width, tile_size):
                            window = Window(col, row, min(tile_size, width - col),
                                            min(tile_size, height - row))
                            # Independent single-band reads avoid a GDAL JP2/VRT
                            # multi-band average/read-order inconsistency.
                            bands = {index: src.read(index, window=window)
                                     for index in (1, 2, 3, 4)}
                            rgb_valid = np.ones(bands[1].shape, dtype=bool)
                            for out_index, source_index in enumerate((3, 2, 1), start=1):
                                values = bands[source_index]
                                rgb_valid &= values != metadata["nodata"]
                                if metadata["saturated"] is not None:
                                    rgb_valid &= values != metadata["saturated"]
                                rgb_out.write(values, out_index, window=window)
                            rgb_out.write_mask(rgb_valid.astype(np.uint8) * 255, window=window)

                            red = bands[3].astype(np.float32) * src.scales[2] + src.offsets[2]
                            nir = bands[4].astype(np.float32) * src.scales[3] + src.offsets[3]
                            denominator = nir + red
                            ndvi_valid = ((bands[3] != metadata["nodata"])
                                          & (bands[4] != metadata["nodata"])
                                          & (red >= 0) & (nir >= 0) & (denominator > 1e-6))
                            if metadata["saturated"] is not None:
                                ndvi_valid &= ((bands[3] != metadata["saturated"])
                                               & (bands[4] != metadata["saturated"]))
                            ndvi = np.full(red.shape, -9999.0, dtype=np.float32)
                            np.divide(nir - red, denominator, out=ndvi, where=ndvi_valid)
                            ndvi_out.write(ndvi, 1, window=window)
                            ndvi_out.write_mask(ndvi_valid.astype(np.uint8) * 255, window=window)
