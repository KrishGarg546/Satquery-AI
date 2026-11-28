"""Chat sessions: persistence + running the agent + structured response assembly."""
from __future__ import annotations

import queue
import threading
from datetime import datetime, timezone
from typing import Callable, Iterator

from sqlalchemy.orm import Session

from app.agents.graph import run_agent
from app.core.errors import NotFoundError, ValidationFailed
from app.database.db import session_scope
from app.database.models import ChatMessage, ChatSession, ImageRecord
from app.schemas import ChatRequest
from app.services.registry import Services
from app.tools.base import ToolContext


def create_session(db: Session, image_ids: list[str], title: str | None = None) -> ChatSession:
    for i in image_ids:
        if db.get(ImageRecord, i) is None:
            raise NotFoundError(f"Image {i} not found.")
    sess = ChatSession(image_ids=image_ids, title=(title or "New conversation")[:200])
    db.add(sess)
    db.commit()
    return sess


def _structured(out: dict, llm_model: str) -> dict:
    results = out.get("results", [])
    evidence, seen = [], set()
    for r in results:
        for e in r.get("evidence", []):
            key = (e["image_id"], e["patch_id"])
            if key not in seen:
                seen.add(key)
                evidence.append(e)
    meas, mseen = [], set()
    for r in results:
        for m in r.get("measurements", []):
            key = (m["label"], m.get("image_id"))
            if key not in mseen:
                mseen.add(key)
                meas.append(m)
    lims = list(dict.fromkeys(l for r in results for l in r.get("limitations", []) if l))
    return {
        "intent": out.get("intent"), "router": out.get("router"), "plan": out.get("plan", []),
        "caveats": out.get("caveats", []),
        "tools": [{"tool": r["tool"], "ok": r["ok"], "summary": r["summary"], "duration_ms": r["duration_ms"],
                   "image_id": r.get("image_id")} for r in results],
        "measurements": meas, "evidence": evidence[:16], "limitations": lims,
        "artifacts": [{"tool": r["tool"], "name": k, "url": v, "image_id": r.get("image_id")}
                      for r in results for k, v in r.get("artifacts", {}).items()],
        "llm_used": out.get("llm_used", False), "llm_model": llm_model if out.get("llm_used") else None,
        "llm_note": out.get("llm_note") or None, "trace": out.get("trace", []),
    }


def handle_chat(db: Session, services: Services, req: ChatRequest, emit: Callable[[dict], None] | None = None) -> dict:
    s = services.settings
    if req.session_id:
        sess = db.get(ChatSession, req.session_id)
        if sess is None:
            raise NotFoundError("Chat session not found.")
    else:
        if not req.image_ids:
            raise ValidationFailed("Select an image before starting a conversation.")
        sess = create_session(db, req.image_ids)
    if not sess.image_ids:
        raise ValidationFailed("This conversation has no image context.")

    prior = [{"role": m.role, "content": m.content} for m in sess.messages][-(s.history_turns * 2):]
    db.add(ChatMessage(session_id=sess.id, role="user", content=req.message))
    if sess.title == "New conversation":
        sess.title = req.message.strip()[:60]
    db.commit()

    ctx = ToolContext(db=db, services=services, image_ids=list(sess.image_ids), question=req.message)
    out = run_agent(ctx, req.message, prior, emit)
    structured = _structured(out, s.llm_model)
    msg = ChatMessage(session_id=sess.id, role="assistant", content=out["answer"], structured=structured)
    db.add(msg)
    sess.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"session_id": sess.id, "message_id": msg.id, "answer": out["answer"], **structured}


def stream_chat(services: Services, req: ChatRequest) -> Iterator[dict]:
    """Run the agent in a worker thread and yield its events (for Server-Sent Events)."""
    q: "queue.Queue[dict | None]" = queue.Queue()

    def worker() -> None:
        try:
            with session_scope() as db:
                result = handle_chat(db, services, req, q.put)
            q.put({"type": "final", "result": result})
        except Exception as e:  # noqa: BLE001
            msg = getattr(e, "message", None) or f"Unexpected error: {e}"
            q.put({"type": "error", "code": getattr(e, "code", "internal_error"), "message": msg})
        finally:
            q.put(None)

    threading.Thread(target=worker, daemon=True).start()
    while (ev := q.get()) is not None:
        yield ev
