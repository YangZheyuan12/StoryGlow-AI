from __future__ import annotations

from enum import StrEnum
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ContractModel(BaseModel):
    """Base class for public API models.

    Rejecting unknown fields keeps accidental frontend/backend contract drift visible.
    """

    model_config = ConfigDict(extra="forbid")


class UIState(StrEnum):
    QUESTION = "question"
    REVIEW = "review"
    DRAFT = "draft"
    COMPLETE = "complete"


class QuestionSlot(StrEnum):
    EVENT = "event"
    SCENE = "scene"
    ACTION = "action"
    RESULT = "result"
    FEELING = "feeling"


class ActionType(StrEnum):
    SUBMIT = "submit"
    ORGANIZE = "organize"
    EDIT_STORY_CARD = "edit_story_card"
    CONFIRM_STORY_CARD = "confirm_story_card"
    GENERATE_DRAFT = "generate_draft"
    REGENERATE = "regenerate"
    FINISH = "finish"
    RESTART = "restart"


ALLOWED_ACTIONS: dict[UIState, frozenset[ActionType]] = {
    UIState.QUESTION: frozenset({ActionType.SUBMIT, ActionType.ORGANIZE}),
    UIState.REVIEW: frozenset({ActionType.EDIT_STORY_CARD, ActionType.CONFIRM_STORY_CARD}),
    UIState.DRAFT: frozenset(
        {ActionType.GENERATE_DRAFT, ActionType.REGENERATE, ActionType.FINISH}
    ),
    UIState.COMPLETE: frozenset({ActionType.RESTART}),
}


class Question(ContractModel):
    slot: QuestionSlot
    text: str = Field(min_length=1, max_length=200)


class StoryCard(ContractModel):
    title: str = Field(min_length=1, max_length=100)
    event: str = Field(min_length=1, max_length=1000)
    action: str | None = Field(default=None, max_length=1000)
    result: str | None = Field(default=None, max_length=1000)
    feeling: str | None = Field(default=None, max_length=1000)


class VerificationStatus(StrEnum):
    PASSED = "passed"
    NEEDS_REVISION = "needs_revision"


class DraftVerification(ContractModel):
    status: VerificationStatus
    issues: list[str] = Field(default_factory=list)


class Draft(ContractModel):
    content: str = Field(min_length=1, max_length=5000)
    verification: DraftVerification


class AvailableAction(ContractModel):
    type: ActionType
    label: str = Field(min_length=1, max_length=40)


class ConversationResponse(ContractModel):
    conversation_id: str = Field(min_length=1, max_length=100)
    version: int = Field(ge=1)
    ui_state: UIState
    message: str = Field(min_length=1, max_length=500)
    question: Question | None = None
    story_card: StoryCard | None = None
    draft: Draft | None = None
    actions: list[AvailableAction] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_state_shape(self) -> Self:
        action_types = {action.type for action in self.actions}
        unsupported = action_types - ALLOWED_ACTIONS[self.ui_state]
        if unsupported:
            names = ", ".join(sorted(action.value for action in unsupported))
            raise ValueError(f"actions not allowed in {self.ui_state.value}: {names}")

        if self.ui_state is UIState.QUESTION:
            if self.question is None:
                raise ValueError("question state requires question")
            if self.draft is not None:
                raise ValueError("question state cannot contain draft")
        elif self.ui_state is UIState.REVIEW:
            if self.story_card is None:
                raise ValueError("review state requires story_card")
            if self.question is not None or self.draft is not None:
                raise ValueError("review state cannot contain question or draft")
        elif self.ui_state is UIState.DRAFT:
            if self.story_card is None:
                raise ValueError("draft state requires story_card")
            if self.question is not None:
                raise ValueError("draft state cannot contain question")
        elif self.ui_state is UIState.COMPLETE:
            if self.story_card is None or self.draft is None:
                raise ValueError("complete state requires story_card and draft")
            if self.question is not None:
                raise ValueError("complete state cannot contain question")

        return self


class MutationRequest(ContractModel):
    request_id: UUID
    expected_version: int = Field(ge=1)


class CreateConversationRequest(ContractModel):
    request_id: UUID


class SubmitTurnRequest(MutationRequest):
    answer: str = Field(min_length=1, max_length=5000)

    @field_validator("answer")
    @classmethod
    def answer_must_contain_text(cls, answer: str) -> str:
        normalized = answer.strip()
        if not normalized:
            raise ValueError("answer must contain text")
        return normalized


class OrganizeConversationRequest(MutationRequest):
    pass


class UpdateStoryCardRequest(MutationRequest):
    story_card: StoryCard


class ConfirmStoryCardRequest(MutationRequest):
    pass


class GenerateDraftRequest(MutationRequest):
    pass


class CompleteConversationRequest(MutationRequest):
    pass
