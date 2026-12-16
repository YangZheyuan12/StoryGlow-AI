from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator

from app.schemas.conversation import ContractModel


class ModelProxyMessage(ContractModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, max_length=30000)

    @field_validator("content")
    @classmethod
    def content_must_contain_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("message content must contain text")
        return normalized


class ModelProxyRequest(ContractModel):
    messages: list[ModelProxyMessage] = Field(min_length=1, max_length=80)
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=1, le=32768)


class ModelProxyUsage(ContractModel):
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)


class ModelProxyResponse(ContractModel):
    content: str = Field(min_length=1, max_length=100000)
    model_name: str = Field(min_length=1, max_length=120)
    provider_request_id: str | None = Field(default=None, max_length=200)
    finish_reason: str | None = Field(default=None, max_length=40)
    usage: ModelProxyUsage
