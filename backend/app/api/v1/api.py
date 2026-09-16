"""API v1 Router Aggregator."""

from fastapi import APIRouter

from app.api.routes import routes_router

api_router = APIRouter()
api_router.include_router(routes_router)

__all__ = ["api_router"]
