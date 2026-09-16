"""FastAPI Main Application Entrypoint for db-analyzer backend.

Configures:
1. Lifespan context manager with structured startup/shutdown logs.
2. CORS middleware respecting restricted origin whitelist.
3. Security headers middleware (OWASP recommendations).
4. Request ID & execution duration tracking middleware.
5. Global exception handler protecting stack traces from client exposure.
6. Rate limiting via SlowAPI.
7. Health check endpoint (/health).
"""

import logging
import time
import uuid
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.api.v1.api import api_router
from app.core.config import settings
from app.core.logging import request_id_ctx_var, setup_logging
from app.core.security import limiter

# Initialize structured JSON logging
setup_logging(settings.LOG_LEVEL)
logger = logging.getLogger("app.main")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Application lifespan manager for startup and shutdown procedures."""
    logger.info(
        "Starting db-analyzer backend engine",
        extra={
            "environment": settings.ENVIRONMENT,
            "version": settings.VERSION,
            "debug": settings.DEBUG,
        }
    )
    yield
    logger.info("Shutting down db-analyzer backend engine")


# Initialize FastAPI application
app = FastAPI(
    title="db-analyzer Backend API",
    description=(
        "AI-assisted database performance, anti-pattern detection, and "
        "remediation engine for Python + PostgreSQL applications."
    ),
    version=settings.VERSION,
    docs_url="/docs" if settings.ENVIRONMENT.lower() not in ("production", "prod") else None,
    redoc_url="/redoc" if settings.ENVIRONMENT.lower() not in ("production", "prod") else None,
    openapi_url=f"{settings.API_V1_PREFIX}/openapi.json" if settings.ENVIRONMENT.lower() not in ("production", "prod") else None,
    lifespan=lifespan,
)

# Attach rate limiter state
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


# ==============================================================================
# Security Headers & Request ID Middleware
# ==============================================================================
@app.middleware("http")
async def request_context_and_security_headers_middleware(
    request: Request, call_next
) -> Response:
    """Assigns unique Request ID, tracks response duration, and injects secure headers."""
    # 1. Resolve or generate request ID
    request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    token = request_id_ctx_var.set(request_id)
    request.state.request_id = request_id

    start_time = time.perf_counter()

    try:
        response: Response = await call_next(request)
    except Exception as exc:
        # Catch all unhandled exceptions escaping route handlers
        logger.exception(
            "Unhandled internal server error caught by middleware",
            exc_info=exc,
            extra={
                "request_id": request_id,
                "path": request.url.path,
                "method": request.method,
            },
        )
        response = JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "detail": "Internal server error. Please contact support with the request ID.",
                "request_id": request_id,
            },
        )
    finally:
        request_id_ctx_var.reset(token)

    process_time = (time.perf_counter() - start_time) * 1000

    # 2. Attach observability headers
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Response-Time-MS"] = f"{process_time:.2f}"

    # 3. Inject strict security headers
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

    # Enforce HTTPS strictly in production (respecting reverse proxy X-Forwarded-Proto)
    if settings.ENVIRONMENT.lower() in ("production", "prod"):
        forwarded_proto = request.headers.get("x-forwarded-proto", "").lower()
        if (request.url.scheme == "http" and forwarded_proto != "https") or forwarded_proto == "http":
            secure_url = request.url.replace(scheme="https")
            return Response(
                status_code=status.HTTP_301_MOVED_PERMANENTLY,
                headers={"Location": str(secure_url)},
            )
        response.headers["Strict-Transport-Security"] = (
            "max-age=31536000; includeSubDomains; preload"
        )

    return response


# ==============================================================================
# CORS Middleware
# ==============================================================================
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID", "X-API-Key"],
)


# ==============================================================================
# Global Exception Handlers (Zero Stack Trace Leakage)
# ==============================================================================
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Format request validation errors consistently with request ID."""
    request_id = getattr(request.state, "request_id", "-")
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "detail": "Request validation failed",
            "errors": exc.errors(),
            "request_id": request_id,
        },
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """Format standard HTTP exceptions consistently."""
    request_id = getattr(request.state, "request_id", "-")
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "detail": exc.detail,
            "request_id": request_id,
        },
        headers=exc.headers,
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Safely catch all unhandled internal errors.

    CRITICAL SECURITY GUARANTEE:
    Stack traces and database error internals are NEVER exposed to the client.
    They are securely logged on the server with the associated request_id.
    """
    request_id = getattr(request.state, "request_id", "-")
    logger.exception(
        "Unhandled internal server error occurred",
        exc_info=exc,
        extra={
            "request_id": request_id,
            "path": request.url.path,
            "method": request.method,
        },
    )
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "detail": "Internal server error. Please contact support with the request ID.",
            "request_id": request_id,
        },
    )


# ==============================================================================
# Health Check Endpoint
# ==============================================================================
@app.get("/health", tags=["Health"], summary="Service Health Check")
async def health_check() -> dict[str, str]:
    """Service health probe endpoint for Docker and monitoring agents."""
    return {
        "status": "healthy",
        "project": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "environment": settings.ENVIRONMENT,
    }


# ==============================================================================
# API Version 1 Routes
# ==============================================================================
app.include_router(api_router, prefix=settings.API_V1_PREFIX)

