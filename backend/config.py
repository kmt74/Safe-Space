import math
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from .ml_modes import MLMode, normalize_ml_mode


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    app_env: str = "development"
    database_url: str = "sqlite:///./data/safespace.db"
    worker_database_url: str = ""
    job_mode: str = "local"
    redis_url: str = "redis://localhost:6379/0"
    ml_url: str = "http://127.0.0.1:8001"
    ml_service_token: str = "development-only-token"
    ml_mode: MLMode = "baseline"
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
    llm_model: str = ""
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_output_mode: Literal["json_schema", "tool"] = "json_schema"
    openrouter_reasoning: Literal["default", "enabled", "disabled"] = "default"
    llm_fallback_provider: str = ""
    llm_fallback_model: str = ""
    brief_timing_enabled: bool = False
    anthropic_api_key: str = ""
    anthropic_model: str = ""
    gemini_api_key: str = ""
    gemini_model: str = ""
    gemini_thinking_level: Literal["default", "minimal", "low", "medium", "high"] = "default"
    gemini_api_base_url: str = "https://generativelanguage.googleapis.com/v1beta/models"
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    cookie_secure: bool = False
    registration_enabled: bool = True
    rate_limit_backend: str = "memory"
    auth_ip_per_minute: int = Field(15, ge=1, le=1000)
    write_ip_per_minute: int = Field(600, ge=1, le=10000)
    write_account_per_minute: int = Field(40, ge=1, le=1000)
    performance_logging_enabled: bool = True
    slow_query_ms: float = Field(100, ge=1, le=60000)
    ml_capacity_retry_seconds: float = Field(0.5, ge=0.1, le=30)
    dispatcher_interval_seconds: float = Field(0.25, ge=0.1, le=30)
    demo_seed: bool = True
    demo_password: str = "LocalDemo-ChangeMe42!"
    max_comment_chars: int = 1000
    ml_timeout_seconds: float = 1.2
    llm_timeout_seconds: float = 40
    job_max_attempts: int = 3
    job_lease_seconds: float = 120
    spam_enabled: bool = True
    spam_window_seconds: int = Field(120, ge=10, le=3600)
    spam_duplicate_threshold: int = Field(3, ge=2, le=20)
    spam_burst_threshold: int = Field(8, ge=3, le=50)
    spam_toxic_threshold: int = Field(3, ge=2, le=20)
    spam_evidence_limit: int = Field(20, ge=3, le=100)
    submission_per_minute: int = Field(10, ge=1, le=100)
    submission_per_ten_minutes: int = Field(20, ge=1, le=500)
    submission_global_per_minute: int = Field(300, ge=1, le=10000)
    pending_per_user: int = Field(10, ge=1, le=100)
    pending_global_limit: int = Field(500, ge=1, le=10000)
    ml_max_concurrent: int = Field(2, ge=1, le=32)
    ml_calls_per_minute: int = Field(120, ge=1, le=10000)
    prediction_cache_seconds: int = Field(3600, ge=1, le=86400)
    llm_max_concurrent: int = Field(2, ge=1, le=16)
    llm_calls_per_minute: int = Field(10, ge=1, le=1000)
    llm_calls_per_day: int = Field(200, ge=1, le=100000)
    llm_max_output_tokens: int = Field(1600, ge=128, le=8192)
    llm_max_input_chars: int = Field(80000, ge=1000, le=200000)

    @field_validator("ml_mode", mode="before")
    @classmethod
    def canonical_ml_mode(cls, value):
        return normalize_ml_mode(value)

    def brief_time_limits(self):
        """Cover sequential primary/fallback calls, then worker and recovery overhead."""
        has_fallback = (
            self.llm_provider != "demo"
            and self.llm_fallback_provider in ("gemini", "anthropic", "openrouter")
            and bool(self.llm_fallback_model.strip())
            and (
                self.llm_fallback_provider != self.llm_provider
                or self.llm_fallback_model.strip()
                != {
                    "gemini": self.gemini_model,
                    "anthropic": self.anthropic_model,
                    "openrouter": self.llm_model,
                }.get(self.llm_provider, "").strip()
            )
        )
        soft = math.ceil(self.llm_timeout_seconds * (2 if has_fallback else 1)) + 15
        hard = soft + 10
        lease = max(self.job_lease_seconds, hard + 15)
        return {
            "soft": soft,
            "hard": hard,
            "lease": lease,
            "visibility": math.ceil(max(180, lease + 30)),
        }


settings = Settings()
