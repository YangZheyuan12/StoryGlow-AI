from __future__ import annotations

from datetime import datetime

from pydantic import Field

from app.schemas.conversation import ContractModel
from app.schemas.model_proxy import ModelProxyMessage


class ModelUsageTotals(ContractModel):
    run_count: int = Field(ge=0)
    succeeded_count: int = Field(ge=0)
    failed_count: int = Field(ge=0)
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)


class ModelRunOut(ContractModel):
    model_run_id: str
    conversation_id: str
    task: str
    model_config_id: str | None
    model_name: str
    status: str
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)
    duration_ms: int | None = Field(default=None, ge=0)
    error_code: str | None = None
    request_messages: list[ModelProxyMessage] = Field(default_factory=list)
    response_content: str | None = None
    created_at: datetime


class ModelUsageResponse(ContractModel):
    account: ModelUsageTotals
    conversation: ModelUsageTotals | None = None
    items: list[ModelRunOut]
    total: int = Field(ge=0)
