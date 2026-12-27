from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal, Self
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
    TIME = "time"
    PLACE = "place"
    PEOPLE = "people"
    SCENE = "scene"  # legacy conversations
    ACTION = "action"
    RESULT = "result"
    FEELING = "feeling"


class ActionType(StrEnum):
    SUBMIT = "submit"
    SKIP = "skip"
    ORGANIZE = "organize"
    TOPIC_NEW = "topic_new"
    TOPIC_KEEP = "topic_keep"
    TOPIC_MERGE = "topic_merge"
    EDIT_STORY_CARD = "edit_story_card"
    CONFIRM_STORY_CARD = "confirm_story_card"
    GENERATE_DRAFT = "generate_draft"
    REGENERATE = "regenerate"
    FINISH = "finish"
    CONTINUE_EDITING = "continue_editing"
    RESTART = "restart"


ALLOWED_ACTIONS: dict[UIState, frozenset[ActionType]] = {
    UIState.QUESTION: frozenset({
        ActionType.SUBMIT, ActionType.SKIP, ActionType.ORGANIZE,
        ActionType.TOPIC_NEW, ActionType.TOPIC_KEEP, ActionType.TOPIC_MERGE,
    }),
    UIState.REVIEW: frozenset(
        {ActionType.SUBMIT, ActionType.EDIT_STORY_CARD, ActionType.CONFIRM_STORY_CARD}
    ),
    UIState.DRAFT: frozenset(
        {ActionType.SUBMIT, ActionType.GENERATE_DRAFT, ActionType.REGENERATE, ActionType.FINISH}
    ),
    UIState.COMPLETE: frozenset({ActionType.CONTINUE_EDITING, ActionType.RESTART}),
}


class Question(ContractModel):
    slot: QuestionSlot
    text: str = Field(min_length=1, max_length=200)


class StoryCard(ContractModel):
    time: str | None = Field(default=None, max_length=1000, exclude_if=lambda value: value is None)
    place: str | None = Field(default=None, max_length=1000, exclude_if=lambda value: value is None)
    people: str | None = Field(default=None, max_length=1000, exclude_if=lambda value: value is None)
    title: str = Field(min_length=1, max_length=100)
    event: str = Field(min_length=1, max_length=1000)
    action: str | None = Field(default=None, max_length=1000)
    result: str | None = Field(default=None, max_length=1000)
    feeling: str | None = Field(default=None, max_length=1000)


class VerificationStatus(StrEnum):
    PASSED = "passed"
    NEEDS_CONFIRMATION = "needs_confirmation"
    NEEDS_REVISION = "needs_revision"


class AIAddition(ContractModel):
    text: str = Field(min_length=1, max_length=5000)
    type: Literal["scene", "emotion", "action", "reflection"]


class DraftVerification(ContractModel):
    status: VerificationStatus
    ai_additions: list[AIAddition] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)


class Draft(ContractModel):
    content: str = Field(min_length=1, max_length=5000)
    verification: DraftVerification
    confirmed_at: datetime | None = None

    @property
    def approved(self) -> bool:
        return self.confirmed_at is not None or (
            self.verification.status == VerificationStatus.PASSED
            and not self.verification.ai_additions
        )


class AvailableAction(ContractModel):
    type: ActionType
    label: str = Field(min_length=1, max_length=40)


class MessageRole(StrEnum):
    GUIDE = "guide"
    DRAFT = "draft"
    EDIT = "edit"
    USER = "user"


class ConversationMessage(ContractModel):
    topic_pending: bool = Field(default=False, exclude_if=lambda value: not value)
    # None for older workflows. Stored in the existing message JSON.
    card_updates: int | None = Field(default=None, ge=0, le=3, exclude_if=lambda value: value is None)
    writing_constraints: str | None = Field(default=None, exclude_if=lambda value: value is None)
    card_ready: bool | None = Field(default=None, exclude_if=lambda value: value is None)
    role: MessageRole
    text: str = Field(min_length=1, max_length=30000)


class UserProfile(ContractModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    age_range: str = Field(alias="ageRange", min_length=1, max_length=40)
    gender: str = Field(min_length=1, max_length=20)
    hobbies: list[str] = Field(default_factory=list, max_length=20)
    occupation: str | None = Field(default=None, max_length=40)
    city: str | None = Field(default=None, max_length=40)

    @field_validator("occupation", "city")
    @classmethod
    def blank_to_none(cls, value: str | None) -> str | None:
        return (value.strip() or None) if value is not None else None

    @field_validator("hobbies")
    @classmethod
    def normalize_hobbies(cls, hobbies: list[str]) -> list[str]:
        normalized = [hobby.strip() for hobby in hobbies if hobby.strip()]
        if any(len(hobby) > 40 for hobby in normalized):
            raise ValueError("each hobby must be at most 40 characters")
        return list(dict.fromkeys(normalized))


class ConversationResponse(ContractModel):
    conversation_id: str = Field(min_length=1, max_length=100)
    model_config_id: str | None = Field(default=None, min_length=1, max_length=66)
    version: int = Field(ge=1)
    ui_state: UIState
    message: str = Field(min_length=1, max_length=500)
    question: Question | None = None
    story_card: StoryCard | None = None
    draft: Draft | None = None
    messages: list[ConversationMessage] = Field(default_factory=list)
    actions: list[AvailableAction] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_state_shape(self) -> Self:
        action_types = {action.type for action in self.actions}
        unsupported = action_types - ALLOWED_ACTIONS[self.ui_state]
        if unsupported:
            names = ", ".join(sorted(action.value for action in unsupported))
            raise ValueError(f"actions not allowed in {self.ui_state.value}: {names}")

        if self.ui_state is UIState.QUESTION:
            if self.question is None and ActionType.SKIP in action_types:
                raise ValueError("question state without a question cannot allow skip")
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
    photo_start: bool = False
    photo_jpeg: str | None = Field(default=None, min_length=4, max_length=1200000, repr=False)
    request_id: UUID
    profile: UserProfile | None = None
    model_config_id: str | None = Field(default=None, min_length=1, max_length=66)


class SelectConversationModelRequest(MutationRequest):
    model_config_id: str | None = Field(default=None, min_length=1, max_length=66)


class StoryPreferences(ContractModel):
    address: Literal["您", "阿姨", "昵称", "不用称呼"]
    nickname: str | None = Field(default=None, min_length=1, max_length=60)
    style: Literal["朴实真诚", "温暖回忆", "轻松幽默"]
    length: Literal["无要求", "100–200 字", "200–400 字", "400–800 字", "100 字以内", "150 字左右", "200 字以上", "300 字左右", "500 字左右", "800 字左右"]
    polish: bool = Field(strict=True)

    @model_validator(mode="after")
    def check_nickname(self) -> Self:
        if (self.address == "昵称") != bool(self.nickname and self.nickname.strip()):
            raise ValueError("使用昵称时请提供昵称，其他称呼请省略昵称")
        return self


class WritingRequest(MutationRequest):
    user_preferences: StoryPreferences | None = None


class SubmitTurnRequest(WritingRequest):
    answer: str = Field(min_length=1, max_length=5000)

    @field_validator("answer")
    @classmethod
    def answer_must_contain_text(cls, answer: str) -> str:
        normalized = answer.strip()
        if not normalized:
            raise ValueError("answer must contain text")
        return normalized


class OrganizeConversationRequest(WritingRequest):
    intent: Literal[
        "organize", "continue_chat", "back_to_card", "continue_editing",
        "topic_new", "topic_keep", "topic_merge",
    ] = "organize"


class SkipQuestionRequest(WritingRequest):
    pass


class UpdateStoryCardRequest(MutationRequest):
    story_card: StoryCard


class ConfirmStoryCardRequest(MutationRequest):
    pass


class GenerateDraftRequest(WritingRequest):
    pass


class ReviewDraftRequest(MutationRequest):
    intent: Literal["confirm", "recheck"]
    content: str | None = Field(default=None, min_length=1, max_length=5000)

    @model_validator(mode="after")
    def check_content(self) -> Self:
        if self.intent == "confirm" and self.content is not None:
            raise ValueError("confirmation cannot replace text")
        if self.intent == "recheck" and not (self.content or "").strip():
            raise ValueError("content required for recheck")
        return self


class CompleteConversationRequest(MutationRequest):
    pass
