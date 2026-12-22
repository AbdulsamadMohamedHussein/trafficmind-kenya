from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()


class Settings:
    """Runtime configuration loaded from environment variables."""

    def __init__(self) -> None:
        self.database_url: str = os.getenv(
            "DATABASE_URL",
            "postgresql+psycopg://trafficmind:change_me_local_only@localhost:5434/trafficmind",
        )
        # 5174 is included because Vite falls back to the next free port when
        # another dev server already holds 5173. Both host spellings are allowed
        # because opening the page on 127.0.0.1 while the API is called on
        # localhost is still a cross-origin request.
        self.cors_origins: list[str] = [
            origin.strip()
            for origin in os.getenv(
                "CORS_ORIGINS",
                "http://localhost:5173,http://localhost:5174,"
                "http://127.0.0.1:5173,http://127.0.0.1:5174",
            ).split(",")
            if origin.strip()
        ]
        self.redis_url: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
        self.google_maps_api_key: str = os.getenv("GOOGLE_MAPS_API_KEY", "")
        self.tomtom_api_key: str = os.getenv("TOMTOM_API_KEY", "")
        self.openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
        self.llm_model: str = os.getenv("LLM_MODEL", "")
        # Optional proxy for the model call: api.openai.com is unreachable on
        # some networks, and the assistant must degrade to its cited template
        # answer instead of failing the whole page when that happens.
        self.llm_proxy: str = os.getenv("LLM_PROXY", "")


settings = Settings()
