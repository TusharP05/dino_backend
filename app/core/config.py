import os
from functools import lru_cache

from pydantic import BaseModel


class Settings(BaseModel):
    database_url: str = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://wallet_user:wallet_pass@db:5432/wallet_db",
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

