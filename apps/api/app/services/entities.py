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
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class PublishedStory:
    story_id: str
    conversation_id: str
    user_id: str
    author_name: str
    title: str
    content: str
    published_at: datetime = field(default_factory=lambda: datetime.now(UTC))
