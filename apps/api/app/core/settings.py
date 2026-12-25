from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    app_env: str = "development"
    api_cors_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"
    )
    api_docs_enabled: bool | None = None
    # Conversation routes require a logged-in user. Disable only for local mock demos.
    vision_api_url: str = ""
    vision_api_key: str = Field(default="", repr=False)
    vision_model: str = ""

    @property
    def vision_enabled(self) -> bool:
        return bool(self.vision_api_url.startswith("https://") and self.vision_model and self.vision_api_key)

    auth_required: bool = True
    # When non-empty, registration must supply this invite code (internal testing).
    registration_invite_code: str = ""
    # Legacy Fernet key for user-supplied model API keys. User-managed model settings
    # are disabled whenever the shared server model below is configured.
    model_config_encryption_key: str = ""
    # Shared OpenAI-compatible model configured only on the server. When enabled, all
    # registered users use it and no model key is exposed to the browser or database.
    system_model_api_url: str = ""
    system_model_api_key: str = Field(default="", repr=False)
    system_model_name: str = ""
    system_model_json_mode: bool = True
    system_model_timeout_seconds: int = Field(default=120, ge=10, le=180)
    # Enabled after the Dify workflows have been updated to call the internal proxy.
    model_proxy_enabled: bool = False
    model_provider_urls: str = "https://api.deepseek.com,https://api.deepseek.com/v1,https://api.openai.com/v1"
    model_proxy_signing_key: str = ""
    model_proxy_token_ttl_seconds: int = Field(default=600, ge=60, le=3600)
    # Demo deployment: every registered user can generate stories without a quota.
    # The legacy quota service remains for data compatibility; 0 keeps it disabled.
    free_generations_per_device: int = Field(default=0, ge=0, le=1000)
    storage_backend: Literal["memory", "postgres"] = "memory"
    agent_backend: Literal["mock", "dify"] = "mock"
    database_url: str = (
        "postgresql+asyncpg://storyglow:change-me-for-non-local-environments"
        "@127.0.0.1:5432/storyglow"
    )
    dify_base_url: str = "https://api.dify.ai/v1"
    dify_api_key: str = ""
    dify_analyze_turn_api_key: str = ""
    dify_compose_question_api_key: str = ""
    dify_write_draft_api_key: str = ""
    dify_verify_draft_api_key: str = ""
    dify_workflow_mode: Literal["three_branch", "four_branch"] = "four_branch"
    dify_workflow_version: str = "1.0.0"
    # Experiment: custom-model conversations may reuse a valid analyze_turn reply
    # instead of always paying for a second compose_question workflow.
    reuse_analysis_question_for_custom_models: bool = False
    dify_timeout_seconds: float = Field(default=120, gt=0, le=120)
    dify_max_retries: int = Field(default=1, ge=0, le=3)
    dify_retry_backoff_seconds: float = Field(default=0.25, ge=0, le=10)

    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    def dify_task_api_keys(self) -> dict[str, str]:
        return {
            "analyze_turn": self.dify_analyze_turn_api_key or self.dify_api_key,
            "compose_question": self.dify_compose_question_api_key or self.dify_api_key,
            "write_draft": self.dify_write_draft_api_key or self.dify_api_key,
            "verify_draft": self.dify_verify_draft_api_key or self.dify_api_key,
        }

    @property
    def system_model_enabled(self) -> bool:
        return bool(
            self.system_model_api_url.startswith("https://")
            and self.system_model_name
            and self.system_model_api_key
        )

    @property
    def system_model_configured(self) -> bool:
        # URL and model may be provisioned before the operator enters the secret.
        # The shared model is activated only after an API key is present.
        return bool(self.system_model_api_key)

    def docs_enabled(self) -> bool:
        """Swagger/ReDoc/openapi.json default to on only in development."""
        if self.api_docs_enabled is not None:
            return self.api_docs_enabled
        return self.app_env == "development"

    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.api_cors_origins.split(",") if origin.strip()]


def get_settings() -> Settings:
    return Settings()
