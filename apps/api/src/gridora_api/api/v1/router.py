"""All /api/v1 routers are included here."""

from __future__ import annotations

from fastapi import APIRouter

from . import (
    auth,
    charts,
    goal_seek,
    history,
    jobs,
    operations,
    pivots,
    price_links,
    shapes,
    shared,
    shares,
    sparklines,
    suggestions,
    tables,
    text_boxes,
    tools,
    workbooks,
    workspaces,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(workspaces.router)
api_router.include_router(jobs.router)
api_router.include_router(workbooks.router)
api_router.include_router(history.router)
api_router.include_router(operations.router)
api_router.include_router(price_links.router)
api_router.include_router(goal_seek.router)
api_router.include_router(sparklines.router)
api_router.include_router(pivots.router)
api_router.include_router(shapes.router)
api_router.include_router(text_boxes.router)
api_router.include_router(tables.router)
api_router.include_router(charts.router)
api_router.include_router(suggestions.router)
api_router.include_router(tools.router)
api_router.include_router(shares.router)
api_router.include_router(shared.router)
