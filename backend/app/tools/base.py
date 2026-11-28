"""Tool framework: context, registry, safe execution."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Callable

from sqlalchemy.orm import Session

from app.core.errors import AppError, NotFoundError, NotReadyError
from app.database.models import ImageRecord
from app.schemas import ToolResult
from app.services.registry import Services

log = logging.getLogger(__name__)


@dataclass
class ToolContext:
    db: Session
    services: Services
    image_ids: list[str]
    question: str = ""


@dataclass
class ToolSpec:
    name: str
    description: str
    args: dict[str, str]
    fn: Callable[..., ToolResult]


REGISTRY: dict[str, ToolSpec] = {}


def tool(name: str, description: str, args: dict[str, str] | None = None):
    def deco(fn):
        REGISTRY[name] = ToolSpec(name, description, args or {}, fn)
        return fn
    return deco


def get_ready_image(ctx: ToolContext, image_id: str | None = None) -> ImageRecord:
    image_id = image_id or (ctx.image_ids[0] if ctx.image_ids else None)
    if not image_id:
        raise NotFoundError("No image is selected.")
    rec = ctx.db.get(ImageRecord, image_id)
    if rec is None:
        raise NotFoundError(f"Image {image_id} not found.")
    if rec.status != "ready":
        raise NotReadyError(f"Image '{rec.filename}' is {rec.status}; wait until processing finishes.")
    return rec


def run_tool(name: str, ctx: ToolContext, **args) -> ToolResult:
    """Execute a tool; failures become ok=False results so the agent can explain them."""
    spec = REGISTRY.get(name)
    if spec is None:
        return ToolResult(tool=name, ok=False, summary=f"Unknown tool '{name}'.")
    t0 = time.perf_counter()
    try:
        res = spec.fn(ctx, **args)
    except AppError as e:
        res = ToolResult(tool=name, ok=False, summary=e.message, image_id=args.get("image_id"),
                         limitations=[e.message])
    except Exception as e:  # noqa: BLE001
        log.exception("tool %s crashed", name)
        res = ToolResult(tool=name, ok=False, summary=f"Tool failed unexpectedly: {e}",
                         image_id=args.get("image_id"))
    res.duration_ms = int((time.perf_counter() - t0) * 1000)
    return res
