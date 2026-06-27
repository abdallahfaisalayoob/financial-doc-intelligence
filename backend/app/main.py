"""FastAPI application entrypoint."""

from __future__ import annotations

import time

from fastapi import FastAPI, Request

from app.api import (
    admin,
    anomaly,
    auth,
    documents,
    export,
    ingest,
    reconciliation,
    review,
    webhooks,
)
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.core.metrics import get_metrics

configure_logging()
settings = get_settings()
log = get_logger("fdi.request")

app = FastAPI(title=settings.app_name, version=settings.version)


@app.middleware("http")
async def observability_middleware(request: Request, call_next):
    """Time + count every request. Logs method/path/status only (no PII/bodies)."""
    start = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - start) * 1000
    metrics = get_metrics()
    metrics.incr("http_requests_total")
    metrics.incr(f"http_status_{response.status_code // 100}xx")
    metrics.observe(f"{request.method} {request.url.path}", elapsed_ms)
    log.info("%s %s -> %s (%.1fms)", request.method, request.url.path, response.status_code, elapsed_ms)
    return response


@app.get("/health", tags=["health"])
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.version,
        "ocr_engine": settings.ocr_engine,
        "llm_extractor": settings.llm_extractor,
    }


app.include_router(auth.router)
app.include_router(documents.router)
app.include_router(review.router)
app.include_router(export.router)
app.include_router(reconciliation.router)
app.include_router(anomaly.router)
app.include_router(webhooks.router)
app.include_router(ingest.router)
app.include_router(admin.router)
