from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import Field

from app.schemas.conversation import ContractModel


class ErrorCode(StrEnum):
    INPUT_MISSING = "INPUT_MISSING"
    CONVERSATION_NOT_FOUND = "CONVERSATION_NOT_FOUND"
    ACTION_NOT_ALLOWED = "ACTION_NOT_ALLOWED"
    VERSION_CONFLICT = "VERSION_CONFLICT"
    DIFY_UNAVAILABLE = "DIFY_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class ErrorDetail(ContractModel):
    code: ErrorCode
    message: str = Field(min_length=1, max_length=500)
    retryable: bool
    request_id: str = Field(min_length=1, max_length=100)
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorResponse(ContractModel):
    error: ErrorDetail
