from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.agents import synthesis
from app.api.deps import Services, Settings, get_db, get_services, get_settings
from app.core.errors import LLMUnavailableError, NotFoundError
from app.schemas import CompareRequest
from app.tools import ToolContext, run_tool

router = APIRouter(prefix="/api", tags=["compare"])


@router.post("/compare")
def compare(body: CompareRequest, db: Session = Depends(get_db), services: Services = Depends(get_services)):
    ctx = ToolContext(db=db, services=services, image_ids=[body.image_a, body.image_b])
    res = run_tool("compare_images", ctx, image_id=body.image_a, image_id_b=body.image_b)
    out = res.model_dump()
    out["narrative"], out["narrative_method"] = None, None
    if res.ok and body.narrate:
        msgs = synthesis.build_messages(
            "Summarise the most significant differences between image A and image B in 3-5 sentences.",
            [], [out], ["Visual difference is not proof of real-world change."])
        try:
            out["narrative"], out["narrative_method"] = services.llm.chat(msgs, num_predict=300), services.settings.llm_model
        except LLMUnavailableError as e:
            out["narrative_method"] = f"unavailable: {e.message}"
    return out


@router.get("/compare/diff.png")
def diff_png(a: str, b: str, s: Settings = Depends(get_settings)):
    p = s.path("compare") / f"{a}_{b}.png"
    if not p.exists():
        raise NotFoundError("Run the comparison first.")
    return FileResponse(p, media_type="image/png")
