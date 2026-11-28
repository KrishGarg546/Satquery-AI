"""Load JPG/PNG/TIFF/GeoTIFF into a bounded-size working raster.

Large rasters are read *decimated* straight from disk (rasterio ``out_shape``) so an
8 GB machine never holds the full-resolution array in memory.
"""
from __future__ import annotations

import logging
import re
import tempfile
import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from app.core.errors import ValidationFailed
from app.image_processing import geo as geomod

log = logging.getLogger(__name__)
Image.MAX_IMAGE_PIXELS = 400_000_000  # still guards against decompression bombs
_PNG_PIL_MAX_PIXELS = 64_000_000


@dataclass
class WorkingRaster:
    rgb: np.ndarray                      # (H, W, 3) uint8
    valid: np.ndarray                    # (H, W) bool - False for nodata / transparent
    orig_width: int
    orig_height: int
    band_count: int
    scale: float                         # working px per original px
    nir: np.ndarray | None = None        # raw float32 (H, W) when a NIR band is present
    red_raw: np.ndarray | None = None
    green_raw: np.ndarray | None = None
    geo: geomod.GeoInfo | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


def _target_size(w: int, h: int, max_px: int) -> tuple[int, int, float]:
    scale = min(1.0, max_px / max(w, h))
    return max(1, round(w * scale)), max(1, round(h * scale)), scale


def _stretch_to_u8(arr: np.ndarray, valid: np.ndarray | None = None) -> np.ndarray:
    """2-98 percentile stretch per band; leaves uint8 inputs untouched."""
    if arr.dtype == np.uint8:
        return arr
    out = np.zeros(arr.shape, dtype=np.uint8)
    for b in range(arr.shape[0]):
        band = arr[b].astype(np.float32)
        sample = band[valid] if valid is not None else band.ravel()
        if not sample.size:
            continue
        lo, hi = np.percentile(sample, [2, 98])
        if hi <= lo:
            hi = lo + 1.0
        out[b] = np.clip((band - lo) / (hi - lo) * 255.0, 0, 255).astype(np.uint8)
    return out


def _load_with_pil(path: Path, max_px: int) -> WorkingRaster:
    try:
        img = Image.open(path)
        ow, oh = img.size
        original_mode = img.mode
        original_bands = len(img.getbands())
        tw, th, scale = _target_size(ow, oh, max_px)
        if img.format == "JPEG" and (tw, th) != (ow, oh):
            img.draft("RGB", (tw, th))
        has_alpha = "A" in img.getbands() or "transparency" in img.info
        alpha = None
        if has_alpha:
            rgba = img.convert("RGBA")
            alpha = np.asarray(rgba.getchannel("A"))
            img = rgba.convert("RGB")
        else:
            img = img.convert("RGB")
        if img.size != (tw, th):
            img = img.resize((tw, th), Image.Resampling.LANCZOS)
        if alpha is not None and alpha.shape != (th, tw):
            alpha = np.asarray(Image.fromarray(alpha).resize((tw, th), Image.Resampling.NEAREST))
    except Exception as e:  # noqa: BLE001
        raise ValidationFailed(f"File could not be read as an image: {e}") from e
    rgb = np.asarray(img, dtype=np.uint8).copy()
    valid = (alpha > 0) if alpha is not None else np.ones(rgb.shape[:2], dtype=bool)
    rgb[~valid] = 0
    meta = {"format": path.suffix.lower().lstrip("."), "mode": original_mode}
    return WorkingRaster(rgb=rgb, valid=valid, orig_width=ow, orig_height=oh,
                         band_count=original_bands, scale=scale, metadata=meta)


def _band_roles(src) -> tuple[int, int, int, int | None, list[str]]:
    """Return 1-based (r, g, b, nir|None) indexes plus notes describing any assumption."""
    import rasterio.enums as re_

    notes: list[str] = []
    descs = [(d or "").lower() for d in (src.descriptions or [None] * src.count)]
    ci = list(src.colorinterp)

    def find(names: tuple[str, ...], ci_val) -> int | None:
        identifiers = [n for n in names if n not in ("red", "green", "blue")]
        for i, description in enumerate(descs):
            normalized = re.sub(r"[^a-z0-9]", "", description)
            words = set(re.findall(r"[a-z]+", description))
            has_identifier = any(
                normalized.startswith(name)
                and (len(normalized) == len(name) or not normalized[len(name)].isdigit()
                     or re.match(r"\d+m", normalized[len(name):]))
                for name in identifiers
            )
            has_color_word = any(name in words for name in names if name in ("red", "green", "blue"))
            if has_identifier or has_color_word:
                return i + 1
        for i, c in enumerate(ci):
            if c == ci_val:
                return i + 1
        return None

    r = find(("red", "b04", "band04", "b4", "band4"), re_.ColorInterp.red)
    g = find(("green", "b03", "band03", "b3", "band3"), re_.ColorInterp.green)
    b = find(("blue", "b02", "band02", "b2", "band2"), re_.ColorInterp.blue)
    nir = None
    for i, d in enumerate(descs):
        normalized = re.sub(r"[^a-z0-9]", "", d)
        if any(normalized.startswith(n) for n in ("nir", "nearinfrared", "b08a", "b08", "band08", "b8a", "b8", "band8")):
            nir = i + 1
            break
    if None in (r, g, b):
        if src.count >= 3:
            r, g, b = 1, 2, 3
            notes.append("Band order not declared in file; assumed bands 1-3 are red, green, blue.")
        else:
            r = g = b = 1
    if nir is None and src.count >= 4:
        if len(ci) < 4 or ci[3] != re_.ColorInterp.alpha:
            nir = 4
            notes.append("Band 4 assumed to be near-infrared (not declared in file); NDVI/NDWI rely on this assumption.")
    return r, g, b, nir, notes


def _load_with_rasterio(path: Path, max_px: int) -> WorkingRaster:
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.errors import NotGeoreferencedWarning
    from rasterio.warp import transform_bounds

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", NotGeoreferencedWarning)
            src = rasterio.open(path)
    except Exception as e:  # noqa: BLE001
        raise ValidationFailed(f"File could not be read as a raster: {e}") from e

    with src:
        ow, oh = src.width, src.height
        tw, th, scale = _target_size(ow, oh, max_px)
        r, g, b, nir, notes = _band_roles(src)
        if src.count == 1 and src.colorinterp[0] == rasterio.enums.ColorInterp.palette:
            indices = src.read(1, out_shape=(th, tw), resampling=Resampling.nearest).astype(np.int64)
            colors = src.colormap(1)
            palette = np.zeros((max(max(colors, default=0), int(indices.max(initial=0))) + 1, 4), dtype=np.uint8)
            palette[:, 3] = 255
            for index, color in colors.items():
                palette[index] = color
            rgba = palette[indices]
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", NotGeoreferencedWarning)
                valid = (src.dataset_mask(out_shape=(th, tw), resampling=Resampling.nearest) > 0) & (rgba[..., 3] > 0)
            rgb = rgba[..., :3].copy()
            rgb[~valid] = 0
            nir_raw = red_raw = green_raw = None
        else:
            wanted = [r, g, b] + ([nir] if nir else [])
            # Read bands one at a time.  On some GDAL JP2/VRT combinations,
            # a multi-band average read can return different values for the
            # first selected band than a single-band read of that same band.
            # Keeping each bounded read independent avoids that decoder/cache
            # inconsistency while still never materializing the source grid.
            read_dtype = np.result_type(*(np.dtype(src.dtypes[index - 1]) for index in wanted))
            raw_data = np.empty((len(wanted), th, tw), dtype=read_dtype)
            valid = np.ones((th, tw), dtype=bool)
            for output_index, source_index in enumerate(wanted):
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", NotGeoreferencedWarning)
                    band = src.read(source_index, out_shape=(th, tw),
                                    resampling=Resampling.average, masked=True)
                    band_mask = src.read_masks(source_index, out_shape=(th, tw),
                                               resampling=Resampling.average)
                valid &= (band_mask >= 128) & ~np.ma.getmaskarray(band)
                raw_data[output_index] = band.data
            selected_scales = [float(src.scales[index - 1]) for index in wanted]
            selected_offsets = [float(src.offsets[index - 1]) for index in wanted]
            rgb = _stretch_to_u8(raw_data[:3], valid).transpose(1, 2, 0)
            rgb[~valid] = 0
            nir_raw = (raw_data[3].astype(np.float32) * selected_scales[3] + selected_offsets[3]) if nir else None
            red_raw = (raw_data[0].astype(np.float32) * selected_scales[0] + selected_offsets[0]) if nir else None
            green_raw = (raw_data[1].astype(np.float32) * selected_scales[1] + selected_offsets[1]) if nir else None
        georef = src.crs is not None and not src.transform.is_identity

        geo_info = None
        if georef:
            bw = None
            try:
                l, btm, rt, tp = transform_bounds(src.crs, "EPSG:4326", *src.bounds)
                bw = {"left": l, "bottom": btm, "right": rt, "top": tp}
            except Exception:  # noqa: BLE001
                pass
            res = (float(src.res[0]), float(src.res[1]))
            psize, parea, area_note = geomod.pixel_size_from_crs(src.crs, res, bw)
            transform = src.transform
            sx, sy = ow / tw, oh / th
            working_transform = (transform.a * sx, transform.b * sy, transform.c,
                                 transform.d * sx, transform.e * sy, transform.f)
            geo_info = geomod.GeoInfo(
                crs=(src.crs.to_string() or src.crs.to_wkt()[:120]),
                epsg=src.crs.to_epsg(),
                is_projected=bool(src.crs.is_projected),
                bounds={"left": src.bounds.left, "bottom": src.bounds.bottom,
                        "right": src.bounds.right, "top": src.bounds.top},
                bounds_wgs84=bw, width=ow, height=oh, count=src.count, dtype=src.dtypes[0],
                resolution=res, pixel_size_m=psize, pixel_area_m2=parea,
                transform=(transform.a, transform.b, transform.c, transform.d, transform.e, transform.f),
                working_transform=working_transform, working_width=tw, working_height=th,
                band_descriptions=list(src.descriptions or []),
                color_interpretation=[c.name for c in src.colorinterp], area_note=area_note,
            )
        else:
            notes.append("File has no georeferencing; geographic bounds and real-world areas are unavailable.")

        descriptions = list(src.descriptions or [])
        def band_label(index: int | None) -> str | None:
            if index is None:
                return None
            return descriptions[index - 1] or f"band {index}"

        tags = src.tags()
        meta = {"format": "sentinel2-safe" if tags.get("SENTINEL2_SAFE") == "YES"
                else path.suffix.lower().lstrip("."),
                "dtype": src.dtypes[0], "driver": src.driver, "georeferenced": georef,
                "band_descriptions": descriptions,
                "band_roles": {"red": band_label(r), "green": band_label(g),
                               "blue": band_label(b), "nir": band_label(nir)},
                "band_scales": [float(value) for value in src.scales],
                "band_offsets": [float(value) for value in src.offsets]}
        if tags.get("SENTINEL2_SAFE") == "YES":
            meta.update({"product_id": tags.get("PRODUCT_ID"),
                         "nodata_value": int(tags["NODATA_DN"]),
                         "saturated_value": int(tags["SATURATED_DN"]) if tags.get("SATURATED_DN") else None,
                         "boa_quantification_value": float(tags["BOA_QUANTIFICATION_VALUE"])})
            notes.append("Sentinel-2 SAFE NoData values were masked; BOA scale and offset were applied to spectral-index inputs.")
        elif path.suffix.lower() == ".jp2" and src.count == 1:
            notes.append("Single-band JP2 loaded as grayscale. Upload its SAFE folder to combine B02/B03/B04 for true colour and B08 for NDVI.")
        return WorkingRaster(
            rgb=np.ascontiguousarray(rgb), valid=valid, orig_width=ow, orig_height=oh,
            band_count=src.count, scale=scale, nir=nir_raw,
            red_raw=red_raw, green_raw=green_raw,
            geo=geo_info, metadata=meta, notes=notes,
        )


def load_working_raster(path: Path, max_px: int = 2048) -> WorkingRaster:
    if path.is_dir():
        from app.image_processing.sentinel2 import build_sentinel2_vrt

        with tempfile.TemporaryDirectory(prefix="satquery-sentinel2-") as temp_dir:
            vrt_path = Path(temp_dir) / "sentinel2.vrt"
            build_sentinel2_vrt(path, vrt_path)
            wr = _load_with_rasterio(vrt_path, max_px)
        return wr
    ext = path.suffix.lower()
    if ext in (".tif", ".tiff"):
        wr = _load_with_rasterio(path, max_px)
    elif ext == ".jp2":
        wr = _load_with_rasterio(path, max_px)
    elif ext == ".png":
        try:
            with Image.open(path) as img:
                use_rasterio = img.width * img.height > _PNG_PIL_MAX_PIXELS
        except Exception:
            use_rasterio = False
        wr = _load_with_rasterio(path, max_px) if use_rasterio else _load_with_pil(path, max_px)
    else:
        wr = _load_with_pil(path, max_px)
    if wr.rgb.ndim != 3 or wr.rgb.shape[2] != 3:
        raise ValidationFailed("Unsupported image layout after decoding.")
    return wr
