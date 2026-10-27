from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: SecretStr | None = None
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "niyogayna"
    postgres_user: str = "niyogayna"
    postgres_password: SecretStr = SecretStr("")
    assemblyai_api_key: SecretStr = SecretStr("")
    assemblyai_speech_model: Literal["universal-3-6-pro", "universal-3-5-pro", "universal-streaming-english", "universal-streaming-multilingual"] = "universal-3-6-pro"
    assemblyai_language: Literal["auto", "en"] = "auto"
    assemblyai_timeout_seconds: int = Field(default=30, ge=10, le=120)
    interview_transcription_concurrency: int = Field(default=2, ge=1, le=4)
    interview_audio_retention_minutes: int = Field(default=30, ge=1, le=1440)
    interview_identity_dir: str = "data/interview_identity"
    interview_media_provider: str = Field(default="p2p", pattern="^(p2p|livekit)$")
    livekit_url: str = ""
    livekit_api_key: SecretStr = SecretStr("")
    livekit_api_secret: SecretStr = SecretStr("")
    webrtc_ice_servers: str = "[]"
    session_hours: int = Field(default=8, ge=1, le=168)
    session_cookie_secure: bool = False # convert into true in production when protocol is https
    ollama_base_url: str = "http://localhost:11434"
    gemini_api_key: SecretStr = SecretStr("")
    mistral_api_key: SecretStr = SecretStr("")
    groq_api_key: SecretStr = SecretStr("")
    openrouter_api_key: SecretStr = SecretStr("")
    cloudflare_api_token: SecretStr = SecretStr("")
    cloudflare_account_id: str = Field(default="", pattern=r"^[a-zA-Z0-9]*$")
    ai_include_legacy_gemini_models: bool = False
    ai_timeout_seconds: int = Field(default=120, ge=5, le=600)
    ai_max_attempts: int = Field(default=3, ge=1, le=5)
    ai_retry_base_seconds: float = Field(default=2, ge=0.1, le=30)
    ai_retry_max_seconds: int = Field(default=120, ge=1, le=600)
    ai_worker_concurrency: int = Field(default=2, ge=1, le=8)
    ai_max_pending_jobs: int = Field(default=50, ge=1, le=1000)
    cv_embedding_model: str = "nomic-embed-text:latest"
    cv_embedding_timeout_seconds: int = Field(default=120, ge=5, le=600)
    document_storage_dir: str = "data/company_documents"
    cv_storage_dir: str = "data/cvs"
    niyogayna_mcp_api_url: str = "http://127.0.0.1:8000"
    application_base_url: str = "http://localhost:8080"
    quick_tunnel_enabled: bool = False
    quick_tunnel_origin: str = "http://localhost:8080"
    public_link_state_file: str = "data/public_links/tunnel.json"
    bluesky_service_url: str = "https://bsky.social"
    bluesky_identifier: str = ""
    bluesky_app_password: SecretStr = SecretStr("")
    blogger_blog_id: str = Field(default="", pattern=r"^\d*$")
    blogger_client_id: str = ""
    blogger_client_secret: SecretStr = SecretStr("")
    blogger_refresh_token: SecretStr = SecretStr("")
    google_drive_client_id: str = ""
    google_drive_client_secret: SecretStr = SecretStr("")
    google_drive_refresh_token: SecretStr = SecretStr("")
    smtp_host: str = ""
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_security: str = Field(default="starttls", pattern=r"^(starttls|ssl)$")
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_from_email: str = ""
    smtp_timeout_seconds: int = Field(default=20, ge=5, le=60)
    log_dir: str = "logs"

    @property
    def db_url(self) -> str | URL:
        if self.database_url:
            return self.database_url.get_secret_value()
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
