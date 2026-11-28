from __future__ import annotations

import json

from fastapi import APIRouter, Depends
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import Services, get_db, get_services
from app.core.errors import NotFoundError
from app.database.models import ChatSession
from app.schemas import ChatRequest, SessionCreate
from app.services import chat as chat_service

router = APIRouter(prefix="/api", tags=["chat"])


def _sess(s: ChatSession) -> dict:
    return {"id": s.id, "title": s.title, "image_ids": s.image_ids, "created_at": s.created_at.isoformat(),
            "updated_at": s.updated_at.isoformat(), "message_count": len(s.messages)}


@router.post("/sessions", status_code=201)
def create_session(body: SessionCreate, db: Session = Depends(get_db)):
    return _sess(chat_service.create_session(db, body.image_ids, body.title))


@router.get("/sessions")
def list_sessions(db: Session = Depends(get_db)):
    return [_sess(s) for s in db.query(ChatSession).order_by(ChatSession.updated_at.desc()).all()]


@router.get("/sessions/{session_id}/messages")
def messages(session_id: str, db: Session = Depends(get_db)):
    s = db.get(ChatSession, session_id)
    if s is None:
        raise NotFoundError("Chat session not found.")
    return {"session": _sess(s), "messages": [
        {"id": m.id, "role": m.role, "content": m.content, "structured": m.structured,
         "created_at": m.created_at.isoformat()} for m in s.messages]}


@router.delete("/sessions/{session_id}", status_code=204)
def delete_session(session_id: str, db: Session = Depends(get_db)):
    s = db.get(ChatSession, session_id)
    if s is None:
        raise NotFoundError("Chat session not found.")
    db.delete(s)
    db.commit()
    return Response(status_code=204)


@router.post("/chat")
def chat(req: ChatRequest, db: Session = Depends(get_db), services: Services = Depends(get_services)):
    return chat_service.handle_chat(db, services, req)


@router.post("/chat/stream")
def chat_stream(req: ChatRequest, services: Services = Depends(get_services)):
    def gen():
        for ev in chat_service.stream_chat(services, req):
            yield f"data: {json.dumps(ev, ensure_ascii=False, default=str)}\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
