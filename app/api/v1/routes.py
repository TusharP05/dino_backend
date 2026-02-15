from fastapi import APIRouter

from app.api.v1 import wallets, health

api_router = APIRouter()

api_router.include_router(health.router, tags=["health"])
api_router.include_router(wallets.router, prefix="/wallets", tags=["wallets"])

