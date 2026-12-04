import os
from functools import lru_cache

from dotenv import load_dotenv

load_dotenv()


class Settings:
    @property
    def database_url(self) -> str:
        url = os.getenv(
            "DATABASE_URL",
            "postgresql+asyncpg://daamkemon:daamkemon@localhost:5432/daamkemon",
        ).strip()  # trailing newline in the env var would corrupt the db name
        if url.startswith("postgres://"):
            url = url.replace("postgres://", "postgresql+asyncpg://", 1)
        elif url.startswith("postgresql://") and not url.startswith("postgresql+asyncpg://"):
            url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
        return url

    @property
    def admin_api_key(self) -> str:
        """Token required by /admin/* endpoints (via the X-Admin-Key header).

        Read live (not cached at import) so tests and deploys can set it
        through the environment. Empty string means "unset"."""
        return os.getenv("ADMIN_API_KEY", "")

    @property
    def environment(self) -> str:
        # Empty when unset so missing ENVIRONMENT fails closed (is_dev == False).
        # Local dev sets ENVIRONMENT=development in backend/.env or docker-compose.yml.
        return os.getenv("ENVIRONMENT", "")

    @property
    def is_dev(self) -> bool:
        return self.environment.strip().lower() in ("development", "dev", "test")

    @property
    def rate_limit_enabled(self) -> bool:
        return os.getenv("RATE_LIMIT_ENABLED", "true").strip().lower() == "true"

    @property
    def redis_url(self) -> str:
        return os.getenv("REDIS_URL", "").strip()

    @property
    def trusted_proxy_hops(self) -> int:
        raw = os.getenv("TRUSTED_PROXY_HOPS", "1").strip()
        try:
            return max(1, int(raw))
        except ValueError:
            return 1

    @property
    def proxy_shared_secret(self) -> str:
        return os.getenv("PROXY_SHARED_SECRET", "").strip()

    @property
    def cors_origins(self) -> list[str]:
        # strip each origin — "a.com, b.com" (space after comma) would otherwise
        # yield " b.com", which never matches an Origin header and silently breaks
        # CORS for every origin but the first.
        return [
            o.strip()
            for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
            if o.strip()
        ]


@lru_cache(maxsize=1)
def settings() -> Settings:
    return Settings()
