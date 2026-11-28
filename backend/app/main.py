from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import chat, compare, images, reports, system
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.logging import setup_logging
from app.database.db import init_db
from app.services import samples

log = logging.getLogger("satquery")


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    s = get_settings()
    init_db()
    samples.ensure_samples(s)
    log.info("SatQuery AI %s started. Data dir: %s", s.version, s.data_dir)
    yield


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title=s.app_name, version=s.version, lifespan=lifespan,
                  description="Vision-language assistant for remote-sensing imagery.")
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"])

    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError):
        return JSONResponse(status_code=exc.status_code, content={"error": {"code": exc.code, "message": exc.message}})

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(x) for x in first.get("loc", []) if x != "body")
        return JSONResponse(status_code=422, content={"error": {
            "code": "invalid_input", "message": f"{loc}: {first.get('msg', 'invalid request')}".strip(": ")}})

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception):
        log.exception("unhandled error")
        return JSONResponse(status_code=500, content={"error": {"code": "internal_error", "message": "Unexpected server error."}})

    for r in (system.router, images.router, chat.router, compare.router, reports.router):
        app.include_router(r)
    return app


app = create_app()
