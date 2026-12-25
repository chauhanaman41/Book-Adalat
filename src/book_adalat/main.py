from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from book_adalat.api import cases, media, sessions
from book_adalat.api.deps import AppState
from book_adalat.api.errors import (
    domain_error_handler,
    unhandled_error_handler,
    validation_error_handler,
)
from book_adalat.api.schemas import HealthResponse
from book_adalat.config import Settings, load_settings
from book_adalat.domain.clock import Clock, SystemClock
from book_adalat.domain.errors import DomainError
from book_adalat.providers.fake.adapters import build_fake_providers
from book_adalat.providers.sarvam.factory import build_sarvam_providers
from book_adalat.services.ledger import CreditLedger
from book_adalat.services.ports import ProviderBundle
from book_adalat.services.trials import TrialService
from book_adalat.storage.database import Database
from book_adalat.storage.models import Base
from book_adalat.storage.private_files import PrivateFileStore
from book_adalat.worker.limits import SlidingWindowLimiter
from book_adalat.worker.runner import JobWorker

logger = logging.getLogger(__name__)


def _ensure_schema(db: Database) -> None:
    """Create tables if a fresh local/test DB has not been migrated via Alembic yet."""
    Base.metadata.create_all(bind=db.engine)


def create_app(
    settings: Settings | None = None,
    *,
    clock: Clock | None = None,
    providers: ProviderBundle | None = None,
    auto_migrate: bool = True,
) -> FastAPI:
    cfg = settings or load_settings()
    cfg.validate_startup()
    cfg.ensure_data_dir()

    clk: Clock = clock or SystemClock()
    db = Database(cfg.sqlite_url)
    files = PrivateFileStore(cfg.private_files_dir)
    ledger = CreditLedger(cfg)
    bundle = providers or (
        build_sarvam_providers(cfg, clock=clk)
        if cfg.PROVIDER_MODE == "live"
        else build_fake_providers(clock=clk)[0]
    )
    limiter = SlidingWindowLimiter()
    trials = TrialService(
        db=db,
        files=files,
        ledger=ledger,
        providers=bundle,
        settings=cfg,
        clock=clk,
    )
    worker = JobWorker(
        db=db,
        files=files,
        ledger=ledger,
        providers=bundle,
        settings=cfg,
        clock=clk,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if auto_migrate:
            _ensure_schema(db)
        if not cfg.DISABLE_WORKER:
            worker.start()
        try:
            yield
        finally:
            if not cfg.DISABLE_WORKER:
                worker.stop(timeout=5.0)
            db.dispose()

    docs_url = None if cfg.is_production else "/api/docs"
    redoc_url = None if cfg.is_production else "/api/redoc"
    openapi_url = None if cfg.is_production else "/api/openapi.json"

    app = FastAPI(
        title="Book Adalat API",
        version="1.0.0",
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
        lifespan=lifespan,
    )
    app.state.ba_state = AppState(settings=cfg, trials=trials, limiter=limiter)
    app.state.db = db
    app.state.worker = worker
    app.state.files = files
    app.state.ledger = ledger
    app.state.providers = bundle
    app.state.clock = clk

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.allowed_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Content-Type",
            "X-CSRF-Token",
            "Idempotency-Key",
            "If-Match",
        ],
        expose_headers=["ETag", "Retry-After", "X-Request-Id"],
    )

    @app.middleware("http")
    async def security_and_request_id(request: Request, call_next: Any) -> Any:
        req_id = str(uuid.uuid4())
        request.state.request_id = req_id
        response = await call_next(request)
        response.headers["X-Request-Id"] = req_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    app.add_exception_handler(DomainError, domain_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, validation_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, unhandled_error_handler)

    @app.get("/health/live", response_model=HealthResponse, tags=["health"])
    def health_live() -> HealthResponse:
        return HealthResponse(status="ok")

    @app.get("/health/ready", response_model=HealthResponse, tags=["health"])
    def health_ready() -> JSONResponse:
        try:
            with db.session() as sess:
                sess.execute(text("SELECT 1"))
            if not cfg.private_files_dir.exists():
                raise OSError("Private storage directory missing.")
            if not cfg.DISABLE_WORKER and not worker.is_healthy:
                return JSONResponse(
                    status_code=503,
                    content={"status": "worker_unhealthy"},
                    headers={"Cache-Control": "no-store"},
                )
        except Exception:
            logger.exception("Readiness check failed")
            return JSONResponse(
                status_code=503,
                content={"status": "unavailable"},
                headers={"Cache-Control": "no-store"},
            )
        return JSONResponse(
            status_code=200,
            content={"status": "ok"},
            headers={"Cache-Control": "no-store"},
        )

    app.include_router(sessions.router)
    app.include_router(cases.router)
    app.include_router(media.router)

    # Optionally serve built static frontend when present at web/dist, with SPA fallback.
    dist_dir = Path(__file__).resolve().parents[2] / "web" / "dist"
    if dist_dir.is_dir():
        index_html = dist_dir / "index.html"
        for spa_route in ("/quest", "/app", "/docs"):

            @app.get(spa_route, include_in_schema=False)
            def _spa_page() -> FileResponse:
                return FileResponse(index_html)

        app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="frontend")

    return app


app = create_app()
