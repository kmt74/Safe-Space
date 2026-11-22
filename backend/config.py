from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    app_env: str = "development"
    database_url: str = "sqlite:///./data/safespace.db"
    worker_database_url: str = ""
    job_mode: str = "local"
    redis_url: str = "redis://localhost:6379/0"
    ml_url: str = "http://127.0.0.1:8001"
    ml_service_token: str = "development-only-token"
    ml_mode: str = "demo"
    model_dir: str = "./artifacts/current"
    ml_fallback_enabled: bool = False
    ml_fallback_model_dir: str = "./artifacts/current"
    ml_circuit_failures: int = Field(3, ge=1, le=100)
    ml_circuit_cooldown_seconds: float = Field(20, ge=1, le=300)
    ml_analysis_retry_enabled: bool = True
    ml_analysis_max_retries: int = Field(3, ge=0, le=5)
    ml_analysis_retry_seconds: float = Field(30, ge=1, le=600)
    ml_rules_shadow_enabled: bool = True
    llm_provider: str = "demo"
    anthropic_api_key: str = ""
    anthropic_model: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.6-flash"
    gemini_api_base_url: str = "https://generativelanguage.googleapis.com/v1beta/models"
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    cookie_secure: bool = False
    registration_enabled: bool = True
    rate_limit_backend: str = "memory"
    demo_seed: bool = True
    demo_password: str = "LocalDemo-ChangeMe42!"
    max_comment_chars: int = 1000
    ml_timeout_seconds: float = 1.2
    llm_timeout_seconds: float = 40
    job_max_attempts: int = 3
    job_lease_seconds: float = 120


settings = Settings()
