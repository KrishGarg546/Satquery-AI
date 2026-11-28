from __future__ import annotations

import io
import logging
from pathlib import Path

import numpy as np
from fastapi import APIRouter, BackgroundTasks, Depends, File, UploadFile
from fastapi.responses import FileResponse, Response
from PIL import Image
from sqlalchemy.orm import Session

from app.api.deps import Services, Settings, get_db, get_services, get_settings
from app.core.errors import AppError, NotFoundError, ValidationFailed
from app.database.models import ImageRecord, PatchRecord
from app.models import landcover as lc
from app.services import ingest, samples
from app.tools import REGISTRY, ToolContext, run_tool

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["images"])


def image_out(r: ImageRecord) -> dict:
    cache = r.analysis_cache or {}
    return {
        "id": r.id, "filename": r.filename, "file_format": r.file_format, "file_size": r.file_size,
        "is_sample": r.is_sample, "status": r.status, "stage": r.stage, "progress": round(r.progress, 3),
        "error": r.error, "index_status": r.index_status, "index_message": r.index_message,
        "orig_width": r.orig_width, "orig_height": r.orig_height, "width": r.width, "height": r.height,
        "scale": r.scale, "band_count": r.band_count, "patch_count": r.patch_count,
        "metadata": r.metadata_json or {}, "geo": r.geo_json, "coverage": cache.get("coverage"),
        "landcover": cache.get("landcover"), "caption": cache.get("caption"),
        "created_at": r.created_at.isoformat(),
        "preview_url": f"/api/images/{r.id}/preview", "thumb_url": f"/api/images/{r.id}/thumb",
    }


def _get(db: Session, image_id: str) -> ImageRecord:
    r = db.get(ImageRecord, image_id)
    if r is None:
        raise NotFoundError("Image not found.")
    return r


@router.post("/images", status_code=201)
def upload_image(background: BackgroundTasks, file: UploadFile = File(...), db: Session = Depends(get_db),
                 s: Settings = Depends(get_settings), services: Services = Depends(get_services)):
    rec = ingest.save_upload(db, s, file.filename or "upload", file.file)
    background.add_task(ingest.process_image, rec.id, services)
    return image_out(rec)


@router.post("/images/sentinel2-safe", status_code=201)
def upload_sentinel2_safe(background: BackgroundTasks, files: list[UploadFile] = File(...),
                          db: Session = Depends(get_db), s: Settings = Depends(get_settings),
                          services: Services = Depends(get_services)):
    rec = ingest.save_sentinel2_safe(db, s, [(file.filename or "", file.file) for file in files])
    background.add_task(ingest.process_image, rec.id, services)
    return image_out(rec)


@router.post("/images/sentinel2-safe/zip", status_code=201)
def upload_sentinel2_safe_zip(background: BackgroundTasks, file: UploadFile = File(...),
                              db: Session = Depends(get_db), s: Settings = Depends(get_settings),
                              services: Services = Depends(get_services)):
    rec = ingest.save_sentinel2_zip(db, s, file.filename or "", file.file)
    background.add_task(ingest.process_image, rec.id, services)
    return image_out(rec)


@router.get("/images")
def list_images(db: Session = Depends(get_db)):
    rows = db.query(ImageRecord).order_by(ImageRecord.created_at.desc()).all()
    return [image_out(r) for r in rows]


@router.get("/images/{image_id}")
def get_image(image_id: str, db: Session = Depends(get_db)):
    return image_out(_get(db, image_id))


@router.delete("/images/{image_id}", status_code=204)
def delete_image(image_id: str, db: Session = Depends(get_db), s: Settings = Depends(get_settings)):
    ingest.delete_image(db, s, image_id)
    return Response(status_code=204)


@router.post("/images/{image_id}/reindex", status_code=202)
def reindex(image_id: str, background: BackgroundTasks, db: Session = Depends(get_db),
            services: Services = Depends(get_services)):
    rec = _get(db, image_id)
    if rec.status == "processing":
        raise AppError("Image is already being processed.", code="busy", status_code=409)
    background.add_task(ingest.process_image, rec.id, services)
    return image_out(rec)


def _file(path: Path, media: str):
    if not path.exists():
        raise NotFoundError("File not available yet.")
    return FileResponse(path, media_type=media, headers={"Cache-Control": "public, max-age=3600"})


@router.get("/images/{image_id}/preview")
def preview(image_id: str, s: Settings = Depends(get_settings)):
    return _file(ingest.preview_path(s, image_id), "image/png")


@router.get("/images/{image_id}/thumb")
def thumb(image_id: str, s: Settings = Depends(get_settings)):
    return _file(ingest.thumb_path(s, image_id), "image/jpeg")


@router.get("/images/{image_id}/derived/{kind}.tif")
def derived_raster(image_id: str, kind: str, db: Session = Depends(get_db), s: Settings = Depends(get_settings)):
    if kind not in ("rgb", "ndvi"):
        raise ValidationFailed("Derived raster kind must be rgb or ndvi.")
    rec = _get(db, image_id)
    if rec.file_format != "sentinel2-safe":
        raise NotFoundError("Derived Sentinel-2 rasters are only available for SAFE uploads.")
    path = ingest.derived_raster_path(s, image_id, kind)
    if not path.exists():
        raise NotFoundError("Derived raster is not available yet.")
    stem = Path(rec.filename).stem or "sentinel2"
    return FileResponse(path, media_type="image/tiff", filename=f"{stem}_{kind}.tif",
                        headers={"Cache-Control": "public, max-age=3600"})


@router.get("/images/{image_id}/patches")
def patches(image_id: str, db: Session = Depends(get_db)):
    _get(db, image_id)
    rows = db.query(PatchRecord).filter(PatchRecord.image_id == image_id).order_by(PatchRecord.idx).all()
    return [{"patch_id": p.patch_id, "idx": p.idx, "x": p.x, "y": p.y, "w": p.w, "h": p.h,
             "label": p.label, "label_prob": p.label_prob} for p in rows]


@router.get("/images/{image_id}/patches/{idx}/thumb")
def patch_thumb(image_id: str, idx: int, s: Settings = Depends(get_settings)):
    return _file(ingest.patch_thumb_path(s, image_id, idx), "image/jpeg")


@router.get("/images/{image_id}/overlay/{kind}.png")
def overlay(image_id: str, kind: str, db: Session = Depends(get_db), s: Settings = Depends(get_settings)):
    """Transparent RGBA overlay at working resolution: vegetation | water | landcover."""
    rec = _get(db, image_id)
    if kind not in ("vegetation", "water", "landcover"):
        raise ValidationFailed("Overlay kind must be vegetation, water or landcover.")
    out = s.path("overlays") / f"{image_id}_{kind}.png"
    if not out.exists():
        src = ingest.mask_path(s, image_id, kind)
        if not src.exists():
            raise NotFoundError("Overlay is not available for this image.")
        m = np.asarray(Image.open(src))
        h, w = rec.height, rec.width
        rgba = np.zeros((h, w, 4), np.uint8)
        if kind == "landcover":
            big = np.kron(m, np.ones((lc.LABEL_DOWNSCALE, lc.LABEL_DOWNSCALE), np.uint8))[:h, :w]
            if big.shape != (h, w):  # pad if the coarse map is a pixel or two short
                big = np.pad(big, ((0, h - big.shape[0]), (0, w - big.shape[1])))
            for i, c in enumerate(lc.CLASSES):
                rgba[big == i + 1] = (*c["color"], 150)
        else:
            colour = (92, 190, 98, 150) if kind == "vegetation" else (64, 156, 255, 160)
            rgba[m > 0] = colour
        Image.fromarray(rgba, "RGBA").save(out)
    return _file(out, "image/png")


@router.post("/images/{image_id}/tools/{tool_name}")
def run_image_tool(image_id: str, tool_name: str, body: dict | None = None, db: Session = Depends(get_db),
                   services: Services = Depends(get_services)):
    """Run one analysis tool directly (used by the Explorer's analysis controls)."""
    _get(db, image_id)
    if tool_name not in REGISTRY or tool_name in ("compare_images",):
        raise ValidationFailed(f"Tool '{tool_name}' cannot be run on a single image.")
    ctx = ToolContext(db=db, services=services, image_ids=[image_id])
    args = {k: v for k, v in (body or {}).items() if k in REGISTRY[tool_name].args}
    args.setdefault("image_id", image_id)
    return run_tool(tool_name, ctx, **args).model_dump()


# ---------------------------------------------------------------- samples
@router.get("/samples")
def list_samples(s: Settings = Depends(get_settings)):
    return samples.ensure_samples(s)


@router.post("/samples/{name}/load", status_code=201)
def load_sample(name: str, background: BackgroundTasks, db: Session = Depends(get_db),
                s: Settings = Depends(get_settings), services: Services = Depends(get_services)):
    samples.ensure_samples(s)
    path = (s.path("samples") / name).resolve()
    if path.parent != s.path("samples").resolve() or not path.exists():
        raise NotFoundError("Sample not found.")
    existing = db.query(ImageRecord).filter(ImageRecord.filename == name, ImageRecord.is_sample.is_(True)).first()
    if existing:
        return image_out(existing)
    with open(path, "rb") as fh:
        rec = ingest.save_upload(db, s, name, fh, is_sample=True)
    background.add_task(ingest.process_image, rec.id, services)
    return image_out(rec)
