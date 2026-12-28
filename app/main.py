"""FastAPI application entrypoint.

Member B owns this file: app factory, OpenAPI metadata, CORS, error handling
and router registration.  It contains no geospatial processing.
"""

from __future__ import annotations

import logging
import os

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1 import districts, environment, insight, layers, regions, environmental, ml, assistant
from collections import defaultdict, deque
from time import monotonic
from starlette.middleware.base import BaseHTTPMiddleware
from app.exceptions import (
    DataNotFoundError,
    DistrictNotFoundError,
    InvalidMonthError,
    ProcessingNotConnectedError,
    ProcessingError,
)
from app.models.schemas import HealthResponse

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)


class AssistantRateLimitMiddleware(BaseHTTPMiddleware):
    """Simple in-process rate limit for assistant requests."""

    def __init__(self, app):
        super().__init__(app)
        self.requests = defaultdict(deque)
        self.limit = 30
        self.window_seconds = 60

    async def dispatch(self, request: Request, call_next):
        if request.url.path.startswith("/api/v1/assistant"):
            client = request.client.host if request.client else "unknown"
            redis_url = os.environ.get("GEOINSIGHT_REDIS_URL")
            if redis_url:
                try:
                    import redis
                    redis_client = redis.from_url(redis_url, decode_responses=True)
                    key = f"geoinsight:assistant:{client}"
                    count = redis_client.incr(key)
                    if count == 1:
                        redis_client.expire(key, self.window_seconds)
                    ttl = redis_client.ttl(key)
                    if count > self.limit:
                        return JSONResponse(
                            status_code=429,
                            headers={"Retry-After": str(max(ttl, 1))},
                            content={"error": {"code": "ASSISTANT_RATE_LIMITED", "message": "Too many assistant requests. Try again later."}},
                        )
                except Exception as exc:
                    logging.getLogger(__name__).warning("Redis rate limiter unavailable; using local fallback: %s", exc)
                    return await self._local_dispatch(request, call_next, client)
            else:
                return await self._local_dispatch(request, call_next, client)
        return await call_next(request)

    async def _local_dispatch(self, request: Request, call_next, client: str):
        now = monotonic()
        timestamps = self.requests[client]
        while timestamps and now - timestamps[0] >= self.window_seconds:
            timestamps.popleft()
        if len(timestamps) >= self.limit:
            return JSONResponse(
                status_code=429,
                headers={"Retry-After": str(self.window_seconds)},
                content={
                    "error": {
                        "code": "ASSISTANT_RATE_LIMITED",
                        "message": "Too many assistant requests. Try again later.",
                    }
                },
            )
        timestamps.append(now)
        return await call_next(request)


class OptionalApiKeyMiddleware(BaseHTTPMiddleware):
    """Require an API key only when GEOINSIGHT_API_KEY is explicitly configured."""

    async def dispatch(self, request: Request, call_next):
        configured_key = os.environ.get("GEOINSIGHT_API_KEY")
        if not configured_key:
            return await call_next(request)
        if request.url.path in {"/healthz", "/readyz", "/openapi.json", "/docs", "/redoc"}:
            return await call_next(request)
        supplied_key = request.headers.get("X-API-Key")
        if supplied_key != configured_key:
            return JSONResponse(
                status_code=401,
                content={
                    "error": {
                        "code": "UNAUTHORIZED",
                        "message": "A valid X-API-Key header is required.",
                    }
                },
            )
        return await call_next(request)

app = FastAPI(
    title="GeoInsight API",
    description=(
        "Geospatial environmental intelligence API for district-level analysis. "
        "Computes average NDVI (Sentinel-2), monthly total rainfall in mm (CHIRPS, "
        "metric total_mm), and surface-water coverage (JRC Global Surface Water) for "
        "any registered district and YYYY-MM month."
    ),
    version="1.0.0",
    license_info={"name": "MIT"},
    openapi_tags=[
        {"name": "Health", "description": "Liveness checks."},
        {"name": "Districts", "description": "District registry and boundary GeoJSON."},
        {"name": "Environment", "description": "NDVI, rainfall and surface-water indicators."},
        {"name": "Layers", "description": "Raster overlays (PNG + bounds) for the web map."},
        {"name": "Insight", "description": "AI-generated, data-grounded insights."},
    ],
)


@app.exception_handler(DistrictNotFoundError)
async def district_not_found_handler(request: Request, exc: DistrictNotFoundError):
    return JSONResponse(
        status_code=404,
        content={"error": {"code": "DISTRICT_NOT_FOUND", "message": str(exc)}},
    )


@app.exception_handler(InvalidMonthError)
async def invalid_month_handler(request: Request, exc: InvalidMonthError):
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "INVALID_MONTH_FORMAT",
                "message": "Month must use YYYY-MM format.",
            }
        },
    )


@app.exception_handler(DataNotFoundError)
async def data_not_found_handler(request: Request, exc: DataNotFoundError):
    return JSONResponse(
        status_code=503,
        content={"error": {"code": "DATA_NOT_FOUND", "message": str(exc)}},
    )


@app.exception_handler(ProcessingNotConnectedError)
async def processing_not_connected_handler(
    request: Request, exc: ProcessingNotConnectedError
):
    return JSONResponse(
        status_code=503,
        content={
            "error": {
                "code": "PROCESSING_NOT_CONNECTED",
                "message": str(exc),
            }
        },
    )


@app.exception_handler(ProcessingError)
async def processing_error_handler(request: Request, exc: ProcessingError):
    return JSONResponse(
        status_code=503,
        content={"error": {"code": "PROCESSING_ERROR", "message": str(exc)}},
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    detail = exc.detail
    if isinstance(detail, dict) and "code" in detail and "message" in detail:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": detail["code"], "message": detail["message"]}},
        )
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": "HTTP_ERROR", "message": str(detail)}},
    )


_default_origins = [
    "http://localhost",
    "http://localhost:3000",
    "http://127.0.0.1",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]

_extra_origins = [
    o.strip()
    for o in os.environ.get(
        "GEOINSIGHT_CORS_ORIGINS", ""
    ).split(",")
    if o.strip()
]

origins = _default_origins + _extra_origins

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(AssistantRateLimitMiddleware)
app.add_middleware(OptionalApiKeyMiddleware)

app.include_router(districts.router)
app.include_router(environment.router)
app.include_router(layers.router)
app.include_router(insight.router)
app.include_router(regions.router)
app.include_router(environmental.router)
app.include_router(ml.router)
app.include_router(assistant.router)


@app.get(
    "/healthz",
    response_model=HealthResponse,
    tags=["Health"],
    summary="Liveness check",
    description="Returns status ok. Does not depend on any geospatial datasets.",
)
def healthz() -> HealthResponse:
    return HealthResponse(status="ok")


@app.get("/readyz", tags=["Health"], summary="Readiness check")
def readyz():
    checks = {"api": "ok"}
    try:
        from app.admin.region_store import list_states
        checks["regions"] = "ok" if list_states(limit=1)["total"] >= 1 else "degraded"
    except Exception as exc:
        checks["regions"] = f"unavailable:{exc.__class__.__name__}"
    if any(str(value).startswith("unavailable") for value in checks.values()):
        return JSONResponse(status_code=503, content={"status": "not_ready", "checks": checks})
    return {"status": "ready", "checks": checks}