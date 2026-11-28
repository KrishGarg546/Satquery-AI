"""Pydantic v2 models shared by tools, agent and API."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

MeasurementKind = Literal["computed", "model_estimate", "metadata"]


class Measurement(BaseModel):
    label: str
    value: float | str
    unit: str = ""
    kind: MeasurementKind
    method: str = ""
    image_id: str | None = None


class BBox(BaseModel):
    x: int
    y: int
    w: int
    h: int


class Evidence(BaseModel):
    image_id: str
    patch_id: str
    idx: int
    score: float
    rank: int
    bbox: BBox
    thumb_url: str
    label: str | None = None
    query: str | None = None


class ToolResult(BaseModel):
    tool: str
    ok: bool
    summary: str
    image_id: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
    measurements: list[Measurement] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    artifacts: dict[str, str] = Field(default_factory=dict)  # name -> URL (overlays, diffs)
    duration_ms: int = 0


class ChatRequest(BaseModel):
    session_id: str | None = None
    message: str = Field(min_length=1, max_length=2000)
    image_ids: list[str] = Field(default_factory=list, max_length=2)


class SessionCreate(BaseModel):
    image_ids: list[str] = Field(min_length=1, max_length=2)
    title: str | None = None


class CompareRequest(BaseModel):
    image_a: str
    image_b: str
    narrate: bool = True


class ReportRequest(BaseModel):
    image_id: str
    image_id_b: str | None = None
