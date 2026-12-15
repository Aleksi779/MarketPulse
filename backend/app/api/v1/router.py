from fastapi import APIRouter

from app.api.v1 import ai, analytics, auth, events, notifications, products, sources, system

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(sources.router)
api_router.include_router(products.router)
api_router.include_router(events.router)
api_router.include_router(ai.router)
api_router.include_router(notifications.router)
api_router.include_router(analytics.router)
api_router.include_router(system.router)

