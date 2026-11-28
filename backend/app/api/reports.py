from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.deps import Services, Settings, get_db, get_services, get_settings
from app.core.errors import NotFoundError, ValidationFailed
from app.database.models import Report
from app.schemas import ReportRequest
from app.services import reports as report_service
from app.tools import ToolContext

router = APIRouter(prefix="/api", tags=["reports"])


def _out(r: Report, settings: Settings | None = None, full: bool = False) -> dict:
    d = {"id": r.id, "title": r.title, "image_ids": r.image_ids, "created_at": r.created_at.isoformat(),
         "summary_method": r.payload.get("summary_method")}
    if full:
        d["markdown"] = report_service.render_markdown(r.payload, settings, "url")
        d["payload"] = r.payload
    return d


@router.post("/reports", status_code=201)
def create_report(body: ReportRequest, db: Session = Depends(get_db), services: Services = Depends(get_services)):
    ctx = ToolContext(db=db, services=services, image_ids=[i for i in (body.image_id, body.image_id_b) if i])
    return _out(report_service.build_report(ctx, body.image_id, body.image_id_b))


@router.get("/reports")
def list_reports(db: Session = Depends(get_db)):
    return [_out(r) for r in db.query(Report).order_by(Report.created_at.desc()).all()]


@router.get("/reports/{report_id}")
def get_report(report_id: str, db: Session = Depends(get_db), s: Settings = Depends(get_settings)):
    r = db.get(Report, report_id)
    if r is None:
        raise NotFoundError("Report not found.")
    return _out(r, s, full=True)


@router.get("/reports/{report_id}/export")
def export_report(report_id: str, format: str = "md", db: Session = Depends(get_db), s: Settings = Depends(get_settings)):
    r = db.get(Report, report_id)
    if r is None:
        raise NotFoundError("Report not found.")
    stem = "satquery-report-" + r.id[:8]
    if format == "md":
        body = report_service.render_markdown(r.payload, s, "data").encode("utf-8")
        return Response(body, media_type="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{stem}.md"'})
    if format == "pdf":
        return Response(report_service.render_pdf(r.payload, s), media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="{stem}.pdf"'})
    raise ValidationFailed("format must be 'md' or 'pdf'.")


@router.delete("/reports/{report_id}", status_code=204)
def delete_report(report_id: str, db: Session = Depends(get_db)):
    r = db.get(Report, report_id)
    if r is None:
        raise NotFoundError("Report not found.")
    db.delete(r)
    db.commit()
    return Response(status_code=204)
