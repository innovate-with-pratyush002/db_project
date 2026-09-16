"""API Route Aggregator for db-analyzer backend."""

from fastapi import APIRouter

from app.api.routes.analysis import router as analysis_router
from app.api.routes.auth import router as auth_router
from app.api.routes.findings import router as findings_router
from app.api.routes.projects import router as projects_router
from app.api.routes.public import router as public_router
from app.api.routes.queries import router as queries_router

routes_router = APIRouter()
routes_router.include_router(auth_router)
routes_router.include_router(projects_router)
routes_router.include_router(analysis_router)
routes_router.include_router(queries_router)
routes_router.include_router(findings_router)
routes_router.include_router(public_router)

__all__ = [
    "routes_router",
    "auth_router",
    "projects_router",
    "analysis_router",
    "queries_router",
    "findings_router",
    "public_router",
]
