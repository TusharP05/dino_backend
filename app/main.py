from fastapi import FastAPI

from app.api.v1.routes import api_router


def create_app() -> FastAPI:
    app = FastAPI(
        title="Dino Ventures Wallet Service",
        version="1.0.0",
        description="Internal wallet service with double-entry ledger, concurrency control, and idempotent APIs.",
    )

    app.include_router(api_router, prefix="/api/v1")

    return app


app = create_app()
