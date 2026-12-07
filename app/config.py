"""Runtime configuration: read-only environment variables, no config files."""
from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All tunables come from ``IP_CLIP_*`` environment variables."""

    model_config = SettingsConfigDict(env_prefix="IP_CLIP_", extra="ignore")

    database_url: str = "postgresql+psycopg://USER:PASSWORD@DB_HOST:5432/clawhunt_2329"
    min_clip_ms: int = 30_000
    max_clip_ms: int = 60_000
    pause_ms: int = 500
    overlap_ratio: float = 0.5


@lru_cache
def get_settings() -> Settings:
    return Settings()
