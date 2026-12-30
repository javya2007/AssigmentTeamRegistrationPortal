from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import re
import time
import traceback
import uuid

from anyio import to_thread
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import InterfaceError as SQLAlchemyInterfaceError
from sqlalchemy.exc import OperationalError as SQLAlchemyOperationalError
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError
from sqlalchemy.orm import Session

# Load environment variables from backend/.env and workspace .env at entry point
load_dotenv(Path(__file__).resolve().parents[1] / ".env")
load_dotenv()

from app.config import get_settings
from app.database import (
    SessionLocal,
    dispose_engine,
    engine,
    ensure_email_schema,
    ensure_faculty_auth_schema,
    ensure_faculty_capacity_schema,
    ensure_faculty_evaluation_schema,
    ensure_faculty_visits_schema,
    ensure_faculty_workflow_v2_schema,
    ensure_performance_indexes,
    ensure_project_title_schema,
    ensure_student_batch_schema,
    ensure_team_approval_schema,
    ensure_team_contact_audit_schema,
    ensure_weekly_activities_schema,
    get_db,
    get_pool_status,
    verify_database_connection,
)
from app.routers import admin, auth, faculty, faculty_portal, portal_data, students, teams
from app.schemas import PortalAvailabilityResponse
from app.seed import ensure_seed_data
from app.services.email_service import (
    get_effective_email_config,
    recover_stale_email_jobs,
)
from app.services.server_management_service import get_portal_availability

_SENSITIVE_LOG_RE = re.compile(
    r"(?i)(password|token|secret|authorization|cookie|refresh_token|client_secret|database_url|dob|date_of_birth)\s*[=:]\s*([^\s,;]+)"
)


def _redact_sensitive_text(text: str) -> str:
    return _SENSITIVE_LOG_RE.sub(r"\1=[REDACTED]", text)


class _StructuredJsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        msg = _redact_sensitive_text(record.getMessage())
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": msg,
        }
        for attr in (
            "request_id",
            "method",
            "route",
            "status",
            "duration_ms",
            "db_duration_ms",
            "role",
            "error_code",
            "latency_tier",
        ):
            val = getattr(record, attr, None)
            if val is not None:
                payload[attr] = val
        if record.exc_info and record.exc_info[0] is not None:
            payload["exception_type"] = record.exc_info[0].__name__
            if record.levelno >= logging.ERROR:
                payload["traceback"] = _redact_sensitive_text(
                    "".join(traceback.format_exception(*record.exc_info))[-2000:]
                )
        return json.dumps(payload, default=str)


if not logging.getLogger().handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(_StructuredJsonFormatter())
    logging.basicConfig(
        level=logging.INFO,
        handlers=[_handler],
    )

logger = logging.getLogger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    email_cfg = get_effective_email_config()
    if not email_cfg.get("gmail_configured"):
        logger.warning(
            "Gmail API OAuth configuration incomplete (%s); core portal remains active.",
            email_cfg.get("sender_error") or "missing OAuth credentials",
        )
    else:
        logger.info(
            "Gmail REST API (OAuth2 HTTPS) email configuration loaded for sender %s.",
            email_cfg["from_email"],
        )

    if settings.is_production and settings.JWT_SECRET_KEY.startswith("dev-only-"):
        logger.warning(
            "Default JWT_SECRET_KEY is in use in production; configure a strong random secret in Railway environment variables."
        )

    db_status = verify_database_connection()
    if not db_status["connected"]:
        logger.error("Database startup check failed: %s", db_status["message"])
    elif db_status["missing_tables"]:
        logger.warning("Database schema incomplete: %s", db_status["message"])
    else:
        logger.info(db_status["message"])
        ensure_email_schema(engine)
        ensure_faculty_capacity_schema(engine)
        if os.getenv("ALEMBIC_MIGRATED_ON_START") != "1":
            ensure_faculty_auth_schema(engine)
            ensure_student_batch_schema(engine)
            ensure_faculty_evaluation_schema(engine)
            ensure_team_approval_schema(engine)
            ensure_team_contact_audit_schema(engine)
            ensure_project_title_schema(engine)
            ensure_weekly_activities_schema(engine)
            ensure_faculty_visits_schema(engine)
            ensure_faculty_workflow_v2_schema(engine)
        ensure_performance_indexes(engine)
        try:
            recovered_jobs = recover_stale_email_jobs()
            if recovered_jobs:
                logger.info("Recovered %s stale email queue jobs.", recovered_jobs)
            from app.services.email_service import (
                AUTO_EVENT_NOTIFICATION_TYPES,
                _parse_bool_env,
                _trigger_background_email_queue,
            )

            if _parse_bool_env("EMAIL_AUTO_SEND_ENABLED", settings.EMAIL_AUTO_SEND_ENABLED):
                _trigger_background_email_queue()
            else:
                _trigger_background_email_queue(notification_types=AUTO_EVENT_NOTIFICATION_TYPES)
        except Exception:
            pass
        if settings.AUTO_SEED_ON_STARTUP:
            try:
                with SessionLocal() as db:
                    ensure_seed_data(db)
            except Exception as exc:
                logger.error("Startup seed failed: %s", type(exc).__name__)
    # Expand AnyIO worker thread pool for sync SQLAlchemy DB handlers under 450-user bursts
    try:
        limiter = to_thread.current_default_thread_limiter()
        limiter.total_tokens = max(40, int(settings.ANYIO_THREAD_TOKENS))
    except Exception:
        pass

    yield

    dispose_engine()


app = FastAPI(
    title="Assignment Team Registration API",
    version="1.0.0",
    description="Production API for college student team registration, validation, locking, and Excel reporting.",
    docs_url="/docs" if settings.ENABLE_API_DOCS else None,
    redoc_url="/redoc" if settings.ENABLE_API_DOCS else None,
    openapi_url="/openapi.json" if settings.ENABLE_API_DOCS else None,
    lifespan=lifespan,
)

class ProductionCORSMiddleware(CORSMiddleware):
    """Ensure valid CORS preflight OPTIONS requests respond with HTTP 204."""

    def preflight_response(self, request_headers):
        response = super().preflight_response(request_headers)
        if response.status_code == 200:
            headers = {
                k: v
                for k, v in response.headers.items()
                if k.lower() not in ("content-length", "content-type")
            }
            return Response(status_code=204, headers=headers)
        return response


app.add_middleware(GZipMiddleware, minimum_size=512)


@app.middleware("http")
async def request_context_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except SQLAlchemyTimeoutError as exc:
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.error(
            "DATABASE_CONNECTION_TIMEOUT [%s] %s %s after %.1fms: %s",
            request_id,
            request.method,
            request.url.path,
            elapsed_ms,
            type(exc).__name__,
            extra={
                "request_id": request_id,
                "method": request.method,
                "route": request.url.path,
                "status": 503,
                "duration_ms": round(elapsed_ms, 1),
                "error_code": "DATABASE_CONNECTION_TIMEOUT",
            },
        )
        return JSONResponse(
            status_code=503,
            content={
                "detail": "Database is temporarily busy. Please try again in a moment.",
                "error_code": "DATABASE_CONNECTION_TIMEOUT",
                "request_id": request_id,
            },
            headers={
                "X-Request-ID": request_id,
                "X-Process-Time-Ms": f"{elapsed_ms:.1f}",
                "Retry-After": "3",
            },
        )
    except (SQLAlchemyInterfaceError, SQLAlchemyOperationalError) as exc:
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.warning(
            "Database connectivity error [%s] %s %s after %.1fms: %s",
            request_id,
            request.method,
            request.url.path,
            elapsed_ms,
            type(exc).__name__,
        )
        return JSONResponse(
            status_code=503,
            content={
                "detail": "Database connection is temporarily unavailable. Please try again in a moment.",
                "request_id": request_id,
            },
            headers={
                "X-Request-ID": request_id,
                "X-Process-Time-Ms": f"{elapsed_ms:.1f}",
                "Retry-After": "2",
            },
        )
    except Exception as exc:
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.exception(
            "Unhandled error [%s] %s %s after %.1fms: %s",
            request_id,
            request.method,
            request.url.path,
            elapsed_ms,
            type(exc).__name__,
        )
        return JSONResponse(
            status_code=500,
            content={
                "detail": "An unexpected server error occurred. Please try again.",
                "request_id": request_id,
            },
            headers={
                "X-Request-ID": request_id,
                "X-Process-Time-Ms": f"{elapsed_ms:.1f}",
            },
        )
    elapsed_ms = (time.perf_counter() - start) * 1000
    rl_headers = getattr(request.state, "rate_limit_headers", None)
    if isinstance(rl_headers, dict):
        for h_name, h_val in rl_headers.items():
            response.headers.setdefault(h_name, h_val)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Process-Time-Ms"] = f"{elapsed_ms:.1f}"
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy", "camera=(), microphone=(), geolocation=(self)"
    )
    if settings.is_production:
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    if response.status_code >= 500:
        logger.error(
            "HTTP %s [%s] %s %s (%.1fms)",
            response.status_code,
            request_id,
            request.method,
            request.url.path,
            elapsed_ms,
            extra={
                "request_id": request_id,
                "method": request.method,
                "route": request.url.path,
                "status": response.status_code,
                "duration_ms": round(elapsed_ms, 1),
            },
        )
    elif elapsed_ms >= 3000:
        logger.warning(
            "CRITICAL_LATENCY [%s] %s %s -> %s (%.1fms)",
            request_id,
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
            extra={
                "request_id": request_id,
                "method": request.method,
                "route": request.url.path,
                "status": response.status_code,
                "duration_ms": round(elapsed_ms, 1),
                "latency_tier": "CRITICAL_LATENCY",
            },
        )
    elif elapsed_ms >= 1000:
        logger.warning(
            "HIGH_LATENCY [%s] %s %s -> %s (%.1fms)",
            request_id,
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
            extra={
                "request_id": request_id,
                "method": request.method,
                "route": request.url.path,
                "status": response.status_code,
                "duration_ms": round(elapsed_ms, 1),
                "latency_tier": "HIGH_LATENCY",
            },
        )
    elif elapsed_ms >= 500:
        logger.warning(
            "SLOW_REQUEST [%s] %s %s -> %s (%.1fms)",
            request_id,
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
            extra={
                "request_id": request_id,
                "method": request.method,
                "route": request.url.path,
                "status": response.status_code,
                "duration_ms": round(elapsed_ms, 1),
                "latency_tier": "SLOW_API_REQUEST",
            },
        )
    return response


# Register ProductionCORSMiddleware last so it is outermost and wraps 500/503 responses.
app.add_middleware(
    ProductionCORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_origin_regex=settings.CORS_ORIGIN_REGEX.strip() or None,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=[
        "Content-Disposition",
        "X-Request-ID",
        "X-Process-Time-Ms",
        "X-RateLimit-Limit",
        "X-RateLimit-Remaining",
        "X-RateLimit-Reset",
        "Retry-After",
    ],
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    logger.exception(
        "Unhandled exception [%s] %s %s: %s",
        request_id,
        request.method,
        request.url.path,
        type(exc).__name__,
    )
    return JSONResponse(
        status_code=500,
        content={
            "detail": "An unexpected server error occurred. Please try again.",
            "request_id": request_id,
        },
        headers={"X-Request-ID": request_id},
    )

app.include_router(auth.router)
app.include_router(students.router)
app.include_router(teams.router)
app.include_router(admin.router)
app.include_router(faculty.router)
app.include_router(faculty_portal.router)
app.include_router(portal_data.router)


_FRONTEND_DIST_DIR = (
    Path(settings.FRONTEND_DIST_DIR)
    if settings.FRONTEND_DIST_DIR.strip()
    else Path(__file__).resolve().parents[2] / "frontend" / "dist"
)
_FRONTEND_INDEX_FILE = _FRONTEND_DIST_DIR / "index.html"
_FRONTEND_ASSETS_DIR = _FRONTEND_DIST_DIR / "assets"

if _FRONTEND_ASSETS_DIR.is_dir():
    app.mount(
        "/assets",
        StaticFiles(directory=str(_FRONTEND_ASSETS_DIR)),
        name="frontend-assets",
    )


@app.get("/")
def service_root():
    if _FRONTEND_INDEX_FILE.is_file():
        return FileResponse(str(_FRONTEND_INDEX_FILE))
    return {
        "service": "Assignment Team Registration API",
        "status": "ok",
        "health": "/health",
    }


def _build_health_response():
    status_info = verify_database_connection()
    if status_info["connected"] and not status_info["missing_tables"]:
        return {
            "status": "ok",
            "database": "connected",
            "target": status_info["target"],
            "pool": get_pool_status(),
        }
    return JSONResponse(
        status_code=503,
        content={
            "status": "degraded",
            "database": "connected" if status_info["connected"] else "disconnected",
            "target": status_info["target"],
            "missing_tables": status_info["missing_tables"],
            "detail": status_info["message"],
        },
    )


@app.get("/health")
def root_health_check():
    return _build_health_response()


@app.get("/health/live")
def health_live():
    """Lightweight process liveness probe (does not query DB or Gmail API)."""
    return {"status": "alive"}


@app.get("/health/ready")
def health_ready():
    """Readiness probe checking PostgreSQL connectivity (independent of Gmail API)."""
    return _build_health_response()


@app.get("/api/health")
def health_check():
    return _build_health_response()


@app.get("/api/portal/status", response_model=PortalAvailabilityResponse)
def public_portal_status(db: Session = Depends(get_db)):
    return get_portal_availability(db)


@app.get("/{full_path:path}", include_in_schema=False)
def serve_spa_fallback(full_path: str):
    if full_path == "api" or full_path.startswith("api/"):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="API endpoint not found.",
        )

    if _FRONTEND_DIST_DIR.is_dir():
        try:
            dist_root = _FRONTEND_DIST_DIR.resolve()
            candidate = (_FRONTEND_DIST_DIR / full_path).resolve()
            if candidate.is_relative_to(dist_root) and candidate.is_file():
                return FileResponse(str(candidate))
        except Exception:
            pass

    if _FRONTEND_INDEX_FILE.is_file():
        return FileResponse(str(_FRONTEND_INDEX_FILE))

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Not found.",
    )
