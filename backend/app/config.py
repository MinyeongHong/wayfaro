from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://jobmatcher:jobmatcher@localhost:5432/jobmatcher"
    llm_provider: str = "claude"
    claude_api_key: SecretStr | None = None
    claude_model: str = "claude-haiku-5-5"
    gemini_api_key: SecretStr | None = None
    gemini_model: str = ""
    cv_match_retention_hours: int = Field(24, ge=1, le=168)
    cv_match_cookie_secure: bool = True
    cv_match_allowed_origins: list[str] = ["http://localhost:5173", "http://localhost:8000"]
    cv_match_session_limit: int = Field(10, ge=1, le=100)
    cv_match_global_pending_limit: int = Field(100, ge=1, le=10000)
    cv_match_global_daily_limit: int = Field(200, ge=1, le=100000)
    request_limit_secret: SecretStr | None = None
    request_window_seconds: int = Field(60, ge=10, le=3600)
    request_network_limit: int = Field(20, ge=1, le=10000)
    request_session_limit: int = Field(5, ge=1, le=1000)
    llm_calls_enabled: bool = True
    llm_calls_per_minute: int = Field(20, ge=1, le=10000)
    llm_calls_per_day: int = Field(400, ge=1, le=100000)
    llm_max_in_flight: int = Field(4, ge=1, le=1000)
    llm_max_output_tokens: int = Field(12000, ge=1, le=32000)
    llm_daily_output_token_budget: int = Field(4800000, ge=1, le=2000000000)
    llm_max_request_bytes: int = Field(350000, ge=1000, le=1000000)
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
