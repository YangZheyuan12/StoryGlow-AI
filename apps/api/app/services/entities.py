from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from app.schemas import (
    ConversationMessage,
    ConversationResponse,
    Draft,
    Question,
    QuestionSlot,
    StoryCard,
    UIState,
    UserProfile,
)


@dataclass
class Conversation:
    conversation_id: str
    creation_request_id: str
    version: int
    ui_state: UIState
    message: str
    current_question: Question | None
    profile: UserProfile | None = None
    follow_up_count: int = 0
    answers: list[str] = field(default_factory=list)
    answer_slots: list[QuestionSlot] = field(default_factory=list)
    skipped_slots: list[QuestionSlot] = field(default_factory=list)
    messages: list[ConversationMessage] = field(default_factory=list)
    story_card: StoryCard | None = None
    confirmed_story_card: StoryCard | None = None
    confirmed_version: int | None = None
    draft: Draft | None = None
    processed_requests: dict[str, ConversationResponse] = field(default_factory=dict)
    user_id: str | None = None
    model_config_id: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass
class InteractionRecord:
    conversation_id: str
    sequence: int
    request_id: str
    action: str
    response: dict[str, object]
    user_input: str | None = None


@dataclass
class User:
    user_id: str
    username: str
    password_hash: str
    display_name: str
    profile: UserProfile | None = None
    is_admin: bool = False
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class PublishedStory:
    story_id: str
    conversation_id: str
    user_id: str
    author_name: str
    title: str
    content: str
    visibility: str = "public"
    published_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class StoryComment:
    comment_id: str
    story_id: str
    user_id: str
    author_name: str
    content: str
    parent_comment_id: str | None = None
    reply_to_name: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class SocialNotification:
    notification_id: str
    user_id: str
    actor_id: str
    actor_name: str
    kind: str
    story_id: str
    story_title: str
    preview: str = ""
    comment_id: str | None = None
    read_at: datetime | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class UserModelConfig:
    model_config_id: str
    user_id: str
    display_name: str
    base_url: str
    api_key_ciphertext: str
    api_key_hint: str
    model_name: str
    api_format: str = "openai_chat_completions"
    json_mode: bool = True
    timeout_seconds: int = 60
    is_default: bool = False
    enabled: bool = True
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class ModelRun:
    model_run_id: str
    user_id: str
    conversation_id: str
    workflow_run_id: str | None
    request_id: str | None
    task: str
    model_config_id: str | None
    model_name: str
    status: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    duration_ms: int | None = None
    error_code: str | None = None
    provider_request_id: str | None = None
    request_payload: dict[str, object] | None = None
    response_payload: dict[str, object] | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(frozen=True)
class ModelUsageAggregate:
    run_count: int = 0
    succeeded_count: int = 0
    failed_count: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
