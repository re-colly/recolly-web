from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_SECRET_MARKERS = (
    "change-me",
    "change_me",
    "replace-me",
    "replace_me",
    "dev-secret",
)


class Settings(BaseSettings):
    app_name: str = "Recolly"
    environment: str = "dev"
    log_format: str = "text"
    metrics_enabled: bool = True

    database_url: str = "postgresql+asyncpg://recolly:recolly@localhost:5433/recolly"
    app_database_url: str = "postgresql+asyncpg://recolly_app:recolly_app@localhost:5433/recolly"
    redis_url: str = "redis://localhost:6380/0"

    jwt_secret: str = "dev-secret-change-me-32-bytes-minimum"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 30

    frontend_origin: str = "http://localhost:3000"
    cookie_secure: bool = False

    github_client_id: str = ""
    github_client_secret: str = ""
    github_oauth_redirect_url: str = "http://localhost:8000/auth/github/callback"
    github_app_id: str = ""
    github_app_slug: str = ""
    github_app_private_key: str = ""
    github_webhook_secret: str = ""
    github_api_base_url: str = "https://api.github.com"

    kek_master_key: str = ""
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    gemini_chat_model: str = "gemini-3.6-flash"
    groq_chat_model: str = "openai/gpt-oss-120b"
    groq_transcribe_model: str = "whisper-large-v3-turbo"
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


def validate_runtime_settings(settings: Settings | None = None) -> None:
    """Fail closed on unsafe production configuration."""
    current = settings or get_settings()
    if current.environment in {"dev", "test"}:
        return
    problems: list[str] = []
    secret = current.jwt_secret.lower()
    if len(current.jwt_secret) < 32 or any(marker in secret for marker in _INSECURE_SECRET_MARKERS):
        problems.append("JWT_SECRET must be a unique value of at least 32 characters")
    if not current.kek_master_key:
        problems.append("KEK_MASTER_KEY is required")
    if current.run_jobs_inline:
        problems.append("RUN_JOBS_INLINE must be false")
    if not current.cookie_secure:
        problems.append("COOKIE_SECURE must be true")
    if problems:
        raise RuntimeError("unsafe production configuration: " + "; ".join(problems))
