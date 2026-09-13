"""API v1 Router Aggregator."""

from fastapi import APIRouter

from app.api.v1.endpoints import auth, projects, queries

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(projects.router)
api_router.include_router(queries.router)
