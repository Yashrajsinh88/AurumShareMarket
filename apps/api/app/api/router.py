from fastapi import APIRouter

from app.api.v1 import (
    ai,
    alerts,
    auth,
    gold,
    india,
    markets,
    news,
    options,
    setups,
    strategies,
    structure,
    system,
    websocket,
    why_moved,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(ai.router)
api_router.include_router(alerts.router)
api_router.include_router(auth.router)
api_router.include_router(markets.router)
api_router.include_router(structure.router)
api_router.include_router(gold.router)
api_router.include_router(india.router)
api_router.include_router(news.router)
api_router.include_router(options.router)
api_router.include_router(setups.router)
api_router.include_router(strategies.router)
api_router.include_router(why_moved.router)
api_router.include_router(system.router)

websocket_router = APIRouter()
websocket_router.include_router(websocket.router)
