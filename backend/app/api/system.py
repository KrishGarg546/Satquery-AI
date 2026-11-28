from __future__ import annotations

import platform
import shutil
import sys

import psutil
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import Services, Settings, get_db, get_services, get_settings
from app.core.errors import ModelUnavailableError
from app.database.models import ChatMessage, ChatSession, ImageRecord, PatchRecord, Report

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
def health(s: Settings = Depends(get_settings)):
    return {"status": "ok", "app": s.app_name, "version": s.version}


@router.get("/system")
def system(s: Settings = Depends(get_settings), services: Services = Depends(get_services)):
    ok, models = services.llm.refresh(force=True)
    mem = psutil.virtual_memory()
    proc = psutil.Process().memory_info().rss
    disk = shutil.disk_usage(s.data_dir)
    try:
        import faiss
        faiss_v = getattr(faiss, "__version__", "unknown")
    except ImportError:  # pragma: no cover
        faiss_v = None
    return {
        "backend": {"status": "ok", "version": s.version},
        "ollama": {"reachable": ok, "host": s.ollama_host, "installed_models": models,
                   "llm_model": s.llm_model, "llm_installed": services.llm.has_model(s.llm_model) if ok else False,
                   "vision_model": s.vision_model, "vision_installed": services.llm.has_model(s.vision_model) if ok else False,
                   "router_mode": s.router_mode},
        "embedder": services.embedder.status(),
        "detector": {"available": services.detector.unavailable_reason() is None,
                     "reason": services.detector.unavailable_reason()},
        "processing": {"patch_size": s.patch_size, "patch_overlap": s.patch_overlap, "max_patches": s.max_patches,
                       "working_max_px": s.working_max_px, "max_upload_mb": s.max_upload_mb},
        "system": {"python": sys.version.split()[0], "platform": platform.platform(), "machine": platform.machine(),
                   "cpu_count": psutil.cpu_count(), "memory_total_gb": round(mem.total / 1e9, 1),
                   "memory_available_gb": round(mem.available / 1e9, 1), "backend_rss_mb": round(proc / 1e6),
                   "disk_free_gb": round(disk.free / 1e9, 1), "faiss": faiss_v},
    }


@router.post("/system/check-embedder")
def check_embedder(services: Services = Depends(get_services)):
    """Force-load CLIP (may download ~600 MB on first use) and report the result."""
    try:
        services.embedder.embed_texts(["test"])
        return {"ok": True, **services.embedder.status()}
    except ModelUnavailableError as e:
        return {"ok": False, "message": e.message, **services.embedder.status()}


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db)):
    images = db.query(ImageRecord).order_by(ImageRecord.created_at.desc()).all()
    sessions = db.query(ChatSession).order_by(ChatSession.updated_at.desc()).all()
    reports = db.query(Report).order_by(Report.created_at.desc()).all()
    activity = (
        [{"type": "upload", "title": f"Uploaded {i.filename}", "at": i.created_at.isoformat(), "ref": i.id} for i in images[:8]]
        + [{"type": "chat", "title": f"Chat: {s.title}", "at": s.updated_at.isoformat(), "ref": s.id} for s in sessions[:8]]
        + [{"type": "report", "title": f"Report: {r.title}", "at": r.created_at.isoformat(), "ref": r.id} for r in reports[:8]]
    )
    activity.sort(key=lambda a: a["at"], reverse=True)
    return {
        "counts": {"images": len(images), "patches": db.query(PatchRecord).count(), "sessions": len(sessions),
                   "messages": db.query(ChatMessage).count(), "reports": len(reports),
                   "ready_images": sum(1 for i in images if i.status == "ready")},
        "recent_images": [{"id": i.id, "filename": i.filename, "status": i.status, "width": i.orig_width,
                           "height": i.orig_height, "thumb_url": f"/api/images/{i.id}/thumb",
                           "created_at": i.created_at.isoformat()} for i in images[:6]],
        "recent_sessions": [{"id": s.id, "title": s.title, "image_ids": s.image_ids,
                             "updated_at": s.updated_at.isoformat()} for s in sessions[:5]],
        "activity": activity[:10],
    }
