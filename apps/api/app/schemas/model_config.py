from __future__ import annotations

from datetime import datetime

from pydantic import Field, field_validator, model_validator

from app.schemas.conversation import ContractModel


def _text(value: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise ValueError("value must contain text")
    return normalized


def _base_url(value: str) -> str:
    normalized = _text(value).rstrip("/")
    if not normalized.startswith(("https://", "http://")):
        raise ValueError("base_url must start with http:// or https://")
    return normalized


class CreateModelConfigRequest(ContractModel):
    display_name: str = Field(min_length=1, max_length=80)
    base_url: str = Field(min_length=8, max_length=500)
    api_key: str = Field(min_length=1, max_length=1000)
    model_name: str = Field(min_length=1, max_length=120)
    json_mode: bool = True
    timeout_seconds: int = Field(default=60, ge=10, le=180)
    is_default: bool = False
    enabled: bool = True

    @field_validator("display_name", "api_key", "model_name")
    @classmethod
    def normalize_text(cls, value: str) -> str:
        return _text(value)

    @field_validator("base_url")
    @classmethod
    def normalize_base_url(cls, value: str) -> str:
        return _base_url(value)


class UpdateModelConfigRequest(ContractModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    base_url: str | None = Field(default=None, min_length=8, max_length=500)
    api_key: str | None = Field(default=None, min_length=1, max_length=1000)
    model_name: str | None = Field(default=None, min_length=1, max_length=120)
    json_mode: bool | None = None
    timeout_seconds: int | None = Field(default=None, ge=10, le=180)
    is_default: bool | None = None
    enabled: bool | None = None

    @field_validator("display_name", "api_key", "model_name")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        return _text(value) if value is not None else None

    @field_validator("base_url")
    @classmethod
    def normalize_optional_base_url(cls, value: str | None) -> str | None:
        return _base_url(value) if value is not None else None

    @model_validator(mode="after")
    def require_change(self) -> UpdateModelConfigRequest:
        if not self.model_fields_set:
            raise ValueError("at least one field must be supplied")
        return self


class ModelConfigOut(ContractModel):
    model_config_id: str
    display_name: str
    base_url: str
    api_key_hint: str
    model_name: str
    api_format: str
    json_mode: bool
    timeout_seconds: int
    is_default: bool
    enabled: bool
    created_at: datetime
    updated_at: datetime


class ModelConfigListResponse(ContractModel):
    items: list[ModelConfigOut]


class ModelConnectionTestResponse(ContractModel):
    ok: bool
    message: str
    model_name: str
    duration_ms: int = Field(ge=0)
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)
