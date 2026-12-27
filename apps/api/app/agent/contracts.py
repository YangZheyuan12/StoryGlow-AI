from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas import DraftVerification, Question, QuestionSlot, StoryCard

AGENT_WORKFLOW_VERSION = "1.0.0"


class WorkflowTask(StrEnum):
    ANALYZE_TURN = "analyze_turn"
    COMPOSE_QUESTION = "compose_question"
    WRITE_DRAFT = "write_draft"
    VERIFY_DRAFT = "verify_draft"


class AgentContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AgentOutputError(AgentContractModel):
    code: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=500)


class AgentOutputEnvelope(AgentContractModel):
    schema_version: Literal["1.0.0"]
    ok: bool
    task: WorkflowTask
    data: dict[str, Any]
    error: AgentOutputError | None

    @model_validator(mode="after")
    def validate_error_shape(self) -> Self:
        if self.ok and self.error is not None:
            raise ValueError("successful output cannot contain an error")
        if not self.ok and self.error is None:
            raise ValueError("failed output requires an error")
        return self


MaterialStatus = Literal["missing", "partial", "sufficient", "not_applicable"]


class MaterialAssessment(AgentContractModel):
    time: MaterialStatus
    place: MaterialStatus
    people: MaterialStatus
    event: MaterialStatus
    action: MaterialStatus
    result: MaterialStatus
    feeling: MaterialStatus


class AnalyzeTurnData(AgentContractModel):
    material_assessment: MaterialAssessment | None = None
    assessment_reason: str | None = Field(default=None, min_length=1, max_length=200)
    topic_relation: Literal["related", "independent", "uncertain", "none"] | None = None
    response_mode: Literal["normal", "skip_detail", "pause", "listen", "stop"] = "normal"
    correction_feedback: str = ""
    writing_constraints: str | None = None
    interview_version: Literal["3.4"] | None = None
    next_action: Literal["ask", "respond", "clarify", "review", "safety", "topic_switch"] | None = None
    facts: StoryCard
    missing_slots: list[QuestionSlot] = Field(default_factory=list)
    ready_to_generate: bool | None = None
    estimated_draft_chars: int | None = Field(default=None, ge=0, le=5000)
    reply: str | None = Field(default=None, min_length=1, max_length=200)
    safety_flag: Literal["safe", "review"]

    @model_validator(mode="after")
    def require_direct_reply(self) -> Self:
        if self.interview_version and (not self.next_action or self.ready_to_generate is None):
            raise ValueError("V3.4 requires explicit action and readiness")
        if self.next_action in ("respond", "clarify") and not (self.reply or "").strip():
            raise ValueError("respond and clarify require a reply")
        return self


class Acknowledgement(AgentContractModel):
    slot: None
    text: str = Field(min_length=1, max_length=200)


class ComposeQuestionData(AgentContractModel):
    question: Question | Acknowledgement


class WriteDraftData(AgentContractModel):
    content: str = Field(min_length=1, max_length=5000)


class VerifyDraftData(DraftVerification):
    pass


class DifyRunData(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str | None = None
    workflow_id: str | None = None
    status: str
    outputs: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    elapsed_time: float | None = None


class DifyBlockingResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    task_id: str | None = None
    workflow_run_id: str | None = None
    data: DifyRunData
