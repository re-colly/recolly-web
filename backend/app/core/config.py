from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Recolly"
    environment: str = "dev"

    database_url: str = "postgresql+asyncpg://recolly:recolly@localhost:5433/recolly"
    app_database_url: str = "postgresql+asyncpg://recolly_app:recolly_app@localhost:5433/recolly"
    redis_url: str = "redis://localhost:6380/0"

    jwt_secret: str = "dev-secret-change-me"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 30

    frontend_origin: str = "http://localhost:3000"
    cookie_secure: bool = False

    github_client_id: str = ""
    github_client_secret: str = ""
    github_oauth_redirect_url: str = "http://localhost:8000/auth/github/callback"
    github_app_id: str = ""
    github_app_private_key: str = ""
    github_webhook_secret: str = ""

    kek_master_key: str = ""
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    gemini_embedding_model: str = "gemini-embedding-001"
    embedding_dim: int = 768
    run_jobs_inline: bool = True

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
