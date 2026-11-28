"""Upload validation, storage and the background processing pipeline.

Pipeline: read -> working raster -> preview -> coverage masks -> patches -> CLIP embeddings
-> FAISS index -> land-cover map. Each stage is recorded on the ImageRecord for the UI.
"""
from __future__ import annotations

import io
import logging
import re
import shutil
import tempfile
import uuid
import zipfile
from pathlib import Path
from pathlib import PurePosixPath
from typing import BinaryIO

import cv2
import numpy as np
from PIL import Image
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError, ModelUnavailableError, NotFoundError, ValidationFailed
from app.database.db import session_scope
from app.database.models import ImageRecord, PatchRecord
from app.image_processing import coverage as cov
from app.image_processing.loader import WorkingRaster, load_working_raster
from app.image_processing.patching import filter_patches_by_valid_fraction, plan_patches
from app.image_processing.sentinel2 import BANDS, build_sentinel2_vrt, write_sentinel2_exports
from app.models import landcover as lc
from app.rag import index as rag_index
from app.services.registry import Services

log = logging.getLogger(__name__)
_CHUNK = 1024 * 1024
_MIN_PATCH_VALID_FRACTION = 0.5


# --------------------------------------------------------------------------- paths
def preview_path(s: Settings, image_id: str) -> Path:
    return s.path("previews") / f"{image_id}.png"


def thumb_path(s: Settings, image_id: str) -> Path:
    return s.path("previews") / f"{image_id}_thumb.jpg"


def mask_path(s: Settings, image_id: str, kind: str) -> Path:
    return s.path("masks") / f"{image_id}_{kind}.png"


def patch_thumb_path(s: Settings, image_id: str, idx: int) -> Path:
    return s.path("patches") / image_id / f"{idx}.jpg"


def derived_raster_path(s: Settings, image_id: str, kind: str) -> Path:
    return s.path("exports") / f"{image_id}_{kind}.tif"


# --------------------------------------------------------------------------- upload
def save_upload(db: Session, s: Settings, filename: str, stream: BinaryIO, *, is_sample: bool = False) -> ImageRecord:
    ext = Path(filename).suffix.lower()
    if ext not in s.allowed_extensions:
        raise ValidationFailed(f"Unsupported file type '{ext or 'unknown'}'. Allowed: {', '.join(s.allowed_extensions)}.")
    image_id = uuid.uuid4().hex
    dest = s.path("uploads") / f"{image_id}{ext}"
    size, limit = 0, s.max_upload_mb * _CHUNK
    try:
        with open(dest, "wb") as f:
            while chunk := stream.read(_CHUNK):
                size += len(chunk)
                if size > limit:
                    raise ValidationFailed(f"File exceeds the {s.max_upload_mb} MB upload limit.")
                f.write(chunk)
        if size == 0:
            raise ValidationFailed("The uploaded file is empty.")
    except Exception:
        dest.unlink(missing_ok=True)
        raise
    rec = ImageRecord(id=image_id, filename=Path(filename).name[:255], stored_path=str(dest),
                      file_format=ext.lstrip("."), file_size=size, is_sample=is_sample,
                      status="uploaded", stage="queued")
    db.add(rec)
    db.commit()
    return rec


def save_sentinel2_safe(db: Session, s: Settings, files: list[tuple[str, BinaryIO]], *,
                        reported_size_bytes: int | None = None) -> ImageRecord:
    if not files:
        raise ValidationFailed("Choose the Sentinel-2 SAFE product folder.")
    limit = s.max_upload_mb * _CHUNK
    total_size = 0
    band_files: dict[str, tuple[str, BinaryIO]] = {}
    metadata_file: tuple[str, BinaryIO] | None = None
    granules: set[str] = set()
    prefixes: set[str] = set()
    safe_names: list[str] = []

    for filename, stream in files:
        try:
            stream.seek(0, 2)
            size = stream.tell()
            stream.seek(0)
        except (OSError, AttributeError) as exc:
            raise ValidationFailed("Uploaded SAFE files could not be read reliably.") from exc
        total_size += size
        if total_size > limit:
            raise ValidationFailed(f"SAFE product exceeds the {s.max_upload_mb} MB upload limit.")
        relative = PurePosixPath(filename.replace("\\", "/"))
        if relative.is_absolute() or ".." in relative.parts:
            raise ValidationFailed("SAFE upload contains an unsafe relative path.")
        if relative.name.upper() == "MTD_MSIL2A.XML":
            if metadata_file is not None:
                raise ValidationFailed("SAFE upload contains multiple MTD_MSIL2A.xml files.")
            metadata_file = (relative.name, stream)
        for part in relative.parts:
            if part.upper().endswith(".SAFE"):
                safe_names.append(part)
        path_parts = relative.parts
        r10m_index = next((i for i, part in enumerate(path_parts) if part.lower() == "r10m"), -1)
        if (r10m_index < 3 or path_parts[r10m_index - 1].lower() != "img_data"
                or path_parts[r10m_index - 3].lower() != "granule"):
            continue
        match = re.search(r"_(B02|B03|B04|B08)_10m\.jp2$", relative.name, re.IGNORECASE)
        if not match:
            continue
        band = match.group(1).upper()
        if band in band_files:
            raise ValidationFailed(f"SAFE upload contains multiple R10m {band} JP2 files.")
        band_files[band] = (relative.name, stream)
        granules.add(path_parts[r10m_index - 2])
        prefixes.add(relative.name.upper().split(f"_{band}_10M", 1)[0])

    missing = [band for band in BANDS if band not in band_files]
    if missing:
        raise ValidationFailed("SAFE product is missing the required 10 m bands: " + ", ".join(missing) + ".")
    if metadata_file is None:
        raise ValidationFailed("Choose the SAFE product folder so MTD_MSIL2A.xml is included.")
    if len(granules) != 1 or len(prefixes) != 1:
        raise ValidationFailed("The selected Sentinel-2 bands must belong to one product granule.")
    stored_size = reported_size_bytes if reported_size_bytes is not None else total_size
    if stored_size > limit:
        raise ValidationFailed(f"SAFE product exceeds the {s.max_upload_mb} MB upload limit.")

    image_id = uuid.uuid4().hex
    safe_name = next((name for name in safe_names if name), "Sentinel-2 SAFE product")
    dest = s.path("uploads") / f"{image_id}.SAFE"
    try:
        metadata_path = dest / "MTD_MSIL2A.xml"
        metadata_path.parent.mkdir(parents=True, exist_ok=True)
        for name, stream in (metadata_file,):
            stream.seek(0)
            with metadata_path.open("wb") as output:
                shutil.copyfileobj(stream, output, _CHUNK)
        band_dir = dest / "GRANULE" / next(iter(granules)) / "IMG_DATA" / "R10m"
        band_dir.mkdir(parents=True, exist_ok=True)
        for band in BANDS:
            name, stream = band_files[band]
            stream.seek(0)
            with (band_dir / name).open("wb") as output:
                shutil.copyfileobj(stream, output, _CHUNK)
        with tempfile.TemporaryDirectory(prefix="satquery-safe-check-") as temp_dir:
            build_sentinel2_vrt(dest, Path(temp_dir) / "validate.vrt")
        rec = ImageRecord(id=image_id, filename=safe_name[:255], stored_path=str(dest),
                          file_format="sentinel2-safe", file_size=stored_size, is_sample=False,
                          status="uploaded", stage="queued")
        db.add(rec)
        db.commit()
        return rec
    except Exception:
        shutil.rmtree(dest, ignore_errors=True)
        raise


def save_sentinel2_zip(db: Session, s: Settings, filename: str,
                       stream: BinaryIO) -> ImageRecord:
    """Import just the metadata and four aligned 10 m JP2s from one SAFE ZIP."""
    if Path(filename).suffix.lower() != ".zip":
        raise ValidationFailed("Choose a .zip archive containing one Sentinel-2 SAFE product.")
    limit = s.max_upload_mb * _CHUNK
    try:
        stream.seek(0, 2)
        archive_size = stream.tell()
        stream.seek(0)
    except (OSError, AttributeError) as exc:
        raise ValidationFailed("SAFE ZIP could not be read reliably.") from exc
    if archive_size <= 0:
        raise ValidationFailed("The uploaded SAFE ZIP is empty.")
    if archive_size > limit:
        raise ValidationFailed(f"SAFE ZIP exceeds the {s.max_upload_mb} MB upload limit.")

    try:
        archive = zipfile.ZipFile(stream)
    except (OSError, zipfile.BadZipFile) as exc:
        raise ValidationFailed("The uploaded file is not a valid ZIP archive.") from exc

    with archive:
        members: dict[str, zipfile.ZipInfo] = {}
        bands: dict[str, zipfile.ZipInfo] = {}
        granules: set[str] = set()
        prefixes: set[str] = set()
        safe_names: set[str] = set()
        for info in archive.infolist():
            if info.is_dir():
                continue
            relative = PurePosixPath(info.filename.replace("\\", "/"))
            if (relative.is_absolute() or ".." in relative.parts
                    or (relative.parts and relative.parts[0].endswith(":"))):
                raise ValidationFailed("SAFE ZIP contains an unsafe file path.")
            if info.flag_bits & 0x1:
                raise ValidationFailed("Encrypted SAFE ZIP entries are not supported.")
            unix_mode = info.external_attr >> 16
            if unix_mode & 0o170000 == 0o120000:
                raise ValidationFailed("SAFE ZIP may not contain symbolic links.")
            for part in relative.parts:
                if part.upper().endswith(".SAFE"):
                    safe_names.add(part)
            if relative.name.upper() == "MTD_MSIL2A.XML":
                if "metadata" in members:
                    raise ValidationFailed("SAFE ZIP contains multiple MTD_MSIL2A.xml files.")
                members["metadata"] = info
            path_parts = relative.parts
            r10m_index = next((i for i, part in enumerate(path_parts) if part.lower() == "r10m"), -1)
            if (r10m_index < 3 or path_parts[r10m_index - 1].lower() != "img_data"
                    or path_parts[r10m_index - 3].lower() != "granule"):
                continue
            match = re.search(r"_(B02|B03|B04|B08)_10m\.jp2$", relative.name, re.IGNORECASE)
            if not match:
                continue
            band = match.group(1).upper()
            if band in bands:
                raise ValidationFailed(f"SAFE ZIP contains multiple R10m {band} JP2 files.")
            bands[band] = info
            granules.add(path_parts[r10m_index - 2])
            prefixes.add(relative.name.upper().split(f"_{band}_10M", 1)[0])

        missing = [band for band in BANDS if band not in bands]
        if missing:
            raise ValidationFailed("SAFE ZIP is missing the required 10 m bands: " + ", ".join(missing) + ".")
        if "metadata" not in members:
            raise ValidationFailed("SAFE ZIP must include MTD_MSIL2A.xml.")
        if len(granules) != 1 or len(prefixes) != 1:
            raise ValidationFailed("The Sentinel-2 bands in the ZIP must belong to one product granule.")
        if len(safe_names) > 1:
            raise ValidationFailed("SAFE ZIP must contain exactly one SAFE product.")
        selected_size = members["metadata"].file_size + sum(info.file_size for info in bands.values())
        if selected_size > limit:
            raise ValidationFailed(f"Uncompressed SAFE bands exceed the {s.max_upload_mb} MB processing limit.")

        safe_name = next(iter(safe_names), "Sentinel2_product.SAFE")
        granule = next(iter(granules))
        with tempfile.TemporaryDirectory(prefix="satquery-safe-zip-") as temp_dir:
            safe_root = Path(temp_dir) / safe_name
            metadata_path = safe_root / "MTD_MSIL2A.xml"
            band_dir = safe_root / "GRANULE" / granule / "IMG_DATA" / "R10m"
            metadata_path.parent.mkdir(parents=True, exist_ok=True)
            band_dir.mkdir(parents=True, exist_ok=True)
            extracted: dict[str, Path] = {"metadata": metadata_path}
            extracted.update({band: band_dir / bands[band].filename.replace("\\", "/").split("/")[-1]
                              for band in BANDS})
            for key, info in [("metadata", members["metadata"]), *((band, bands[band]) for band in BANDS)]:
                output_path = extracted[key]
                written = 0
                try:
                    with archive.open(info, "r") as source, output_path.open("wb") as output:
                        while chunk := source.read(_CHUNK):
                            written += len(chunk)
                            if written > info.file_size or written > limit:
                                raise ValidationFailed("SAFE ZIP entry expanded beyond its declared size.")
                            output.write(chunk)
                except (OSError, RuntimeError, EOFError, zipfile.BadZipFile) as exc:
                    raise ValidationFailed("A required SAFE ZIP entry could not be extracted.") from exc
                if written != info.file_size:
                    raise ValidationFailed("SAFE ZIP entry size did not match its directory record.")

            files = [(f"{safe_name}/MTD_MSIL2A.xml", extracted["metadata"].open("rb"))]
            files.extend((f"{safe_name}/GRANULE/{granule}/IMG_DATA/R10m/{extracted[band].name}",
                          extracted[band].open("rb")) for band in BANDS)
            try:
                return save_sentinel2_safe(db, s, files, reported_size_bytes=archive_size)
            finally:
                for _, extracted_stream in files:
                    extracted_stream.close()


def delete_image(db: Session, s: Settings, image_id: str) -> None:
    rec = db.get(ImageRecord, image_id)
    if not rec:
        raise NotFoundError("Image not found.")
    stored = Path(rec.stored_path)
    if stored.is_dir():
        shutil.rmtree(stored, ignore_errors=True)
    else:
        stored.unlink(missing_ok=True)
    preview_path(s, image_id).unlink(missing_ok=True)
    thumb_path(s, image_id).unlink(missing_ok=True)
    for kind in ("vegetation", "water", "valid", "landcover"):
        mask_path(s, image_id, kind).unlink(missing_ok=True)
    for kind in ("rgb", "ndvi"):
        derived_raster_path(s, image_id, kind).unlink(missing_ok=True)
    for f in s.path("overlays").glob(f"{image_id}_*"):
        f.unlink(missing_ok=True)
    for f in s.path("compare").glob(f"*{image_id}*"):
        f.unlink(missing_ok=True)
    shutil.rmtree(s.path("patches") / image_id, ignore_errors=True)
    rag_index.drop_index(s, image_id)
    db.delete(rec)
    db.commit()


# --------------------------------------------------------------------------- pipeline
def _set(db: Session, rec: ImageRecord, **kw) -> None:
    for k, v in kw.items():
        setattr(rec, k, v)
    db.commit()


def _write_png(path: Path, arr: np.ndarray) -> None:
    Image.fromarray(arr).save(path, format="PNG", optimize=False)


def _image_metadata(rec: ImageRecord, wr: WorkingRaster) -> dict:
    rgb = wr.rgb[wr.valid] if wr.valid.any() else wr.rgb.reshape(-1, 3)
    metadata = {
        **wr.metadata,
        "original_width": wr.orig_width, "original_height": wr.orig_height,
        "working_width": wr.rgb.shape[1], "working_height": wr.rgb.shape[0],
        "downscale_factor": round(wr.scale, 4), "bands": wr.band_count,
        "megapixels": round(wr.orig_width * wr.orig_height / 1e6, 2),
        "file_size_bytes": rec.file_size,
        "mean_rgb": [round(float(v), 1) for v in rgb.mean(axis=0)],
        "valid_pixel_percent": round(100.0 * float(wr.valid.mean()), 2),
        "notes": wr.notes,
    }
    if rec.file_format == "sentinel2-safe":
        metadata["derived_rasters"] = {
            "rgb": f"/api/images/{rec.id}/derived/rgb.tif",
            "ndvi": f"/api/images/{rec.id}/derived/ndvi.tif",
        }
    return metadata


def process_image(image_id: str, services: Services) -> None:
    """Run the whole pipeline. Never raises: failures are stored on the record."""
    s = services.settings
    with session_scope() as db:
        rec = db.get(ImageRecord, image_id)
        if rec is None:
            return
        try:
            _process(db, rec, services)
        except AppError as e:
            log.warning("processing failed for %s: %s", image_id, e.message)
            db.rollback()
            _set(db, rec, status="failed", stage="failed", error=e.message)
        except Exception as e:  # noqa: BLE001
            log.exception("processing crashed for %s", image_id)
            db.rollback()
            _set(db, rec, status="failed", stage="failed", error=f"Unexpected error: {e}")


def _process(db: Session, rec: ImageRecord, services: Services) -> None:
    s = services.settings
    image_id = rec.id
    _set(db, rec, status="processing", stage="reading", progress=0.05, error=None,
         index_status="none", index_message=None)
    # clear any previous patches (re-index path)
    db.query(PatchRecord).filter(PatchRecord.image_id == image_id).delete()
    db.commit()
    shutil.rmtree(s.path("patches") / image_id, ignore_errors=True)
    rag_index.drop_index(s, image_id)
    for kind in ("rgb", "ndvi"):
        derived_raster_path(s, image_id, kind).unlink(missing_ok=True)

    wr = load_working_raster(Path(rec.stored_path), s.working_max_px)
    if rec.file_format == "sentinel2-safe":
        write_sentinel2_exports(
            Path(rec.stored_path), derived_raster_path(s, image_id, "rgb"),
            derived_raster_path(s, image_id, "ndvi"),
        )
    h, w = wr.rgb.shape[:2]
    _write_png(preview_path(s, image_id), wr.rgb)
    th = Image.fromarray(wr.rgb)
    th.thumbnail((480, 480))
    th.save(thumb_path(s, image_id), "JPEG", quality=85)

    _set(db, rec, stage="measuring", progress=0.2, orig_width=wr.orig_width, orig_height=wr.orig_height,
         width=w, height=h, scale=wr.scale, band_count=wr.band_count,
         metadata_json=_image_metadata(rec, wr), geo_json=wr.geo.to_dict() if wr.geo else None)

    band_roles = wr.metadata.get("band_roles", {})
    masks = cov.compute_masks(wr.rgb, wr.valid, wr.nir, wr.red_raw, wr.green_raw,
                              red_name=band_roles.get("red"), green_name=band_roles.get("green"),
                              nir_name=band_roles.get("nir"))
    _write_png(mask_path(s, image_id, "vegetation"), (masks.vegetation * 255).astype(np.uint8))
    _write_png(mask_path(s, image_id, "water"), (masks.water * 255).astype(np.uint8))
    _write_png(mask_path(s, image_id, "valid"), (wr.valid * 255).astype(np.uint8))
    cache = dict(rec.analysis_cache or {})
    cache.pop("landcover", None)
    cache["coverage"] = {
        "vegetation": {**cov.coverage_stats(masks.vegetation, wr.valid), "method": masks.vegetation_method},
        "water": {**cov.coverage_stats(masks.water, wr.valid), "method": masks.water_method},
    }
    _set(db, rec, analysis_cache=cache, stage="patching", progress=0.3)

    planned_boxes, size = plan_patches(w, h, s.patch_size, s.patch_overlap, s.max_patches)
    boxes, patch_valid_fractions = filter_patches_by_valid_fraction(
        planned_boxes, wr.valid, _MIN_PATCH_VALID_FRACTION
    )
    patch_dir = s.path("patches") / image_id
    patch_dir.mkdir(parents=True, exist_ok=True)
    crops: list[Image.Image] = []
    full = Image.fromarray(wr.rgb)
    for b in boxes:
        crop = full.crop((b.x, b.y, b.x + b.w, b.y + b.h))
        crops.append(crop)
        t = crop.copy()
        t.thumbnail((192, 192))
        t.save(patch_dir / f"{b.idx}.jpg", "JPEG", quality=85)
    db.add_all([PatchRecord(image_id=image_id, idx=b.idx, x=b.x, y=b.y, w=b.w, h=b.h) for b in boxes])
    meta = dict(rec.metadata_json)
    meta.update({"patch_size_effective": size, "patch_overlap": s.patch_overlap,
                 "patch_grid": {"columns": len({b.x for b in boxes}), "rows": len({b.y for b in boxes})},
                 "patches_excluded_low_valid_fraction": len(planned_boxes) - len(boxes),
                 "patch_min_valid_fraction": _MIN_PATCH_VALID_FRACTION,
                 "patch_valid_fraction_min": min(patch_valid_fractions) if patch_valid_fractions else None})
    _set(db, rec, patch_count=len(boxes), metadata_json=meta, stage="embedding", progress=0.35)

    # ---- embeddings + FAISS + land cover (optional: needs CLIP) ----
    if not boxes:
        _set(db, rec, index_status="unavailable",
             index_message="No patches contain at least 50% valid image pixels.")
    else:
        try:
            embedder = services.embedder
            chunks: list[np.ndarray] = []
            step = max(1, s.embed_batch_size)
            for i in range(0, len(crops), step):
                chunks.append(embedder.embed_images(crops[i:i + step]))
                _set(db, rec, progress=0.35 + 0.5 * min(1.0, (i + step) / len(crops)))
            embs = np.concatenate(chunks, axis=0)
            _set(db, rec, stage="indexing", progress=0.88)
            rag_index.build_index(s, image_id, embs, embedder.name)

            probs = lc.classify_patches(embedder, embs)
            labels = probs.argmax(axis=1).tolist()
            rows = {p.idx: p for p in db.query(PatchRecord).filter(PatchRecord.image_id == image_id)}
            for i, lab in enumerate(labels):
                rows[i].label = lc.NAMES[lab]
                rows[i].label_prob = float(probs[i, lab])
            label_map = lc.paint_label_map(boxes, labels, w, h)
            _write_png(mask_path(s, image_id, "landcover"), label_map)
            cache = dict(rec.analysis_cache)
            cache["landcover"] = lc.summarize(label_map, labels)
            _set(db, rec, analysis_cache=cache, index_status="ready", index_message=None)
        except ModelUnavailableError as e:
            log.warning("embeddings unavailable for %s: %s", image_id, e.message)
            _set(db, rec, index_status="unavailable", index_message=e.message)

    _set(db, rec, status="ready", stage="done", progress=1.0)
    log.info("image %s ready: %dx%d, %d patches, index=%s", image_id, w, h, len(boxes), rec.index_status)
