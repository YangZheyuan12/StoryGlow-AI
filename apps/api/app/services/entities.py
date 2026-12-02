from __future__ import annotations

from dataclasses import dataclass, field

from app.schemas import ConversationResponse, Draft, Question, StoryCard, UIState


@dataclass
class Conversation:
    conversation_id: str
    creation_request_id: str
    version: int
    ui_state: UIState
    message: str
    current_question: Question | None
    follow_up_count: int = 0
    answers: list[str] = field(default_factory=list)
    story_card: StoryCard | None = None
    confirmed_story_card: StoryCard | None = None
    confirmed_version: int | None = None
    draft: Draft | None = None
    processed_requests: dict[str, ConversationResponse] = field(default_factory=dict)


@dataclass
class InteractionRecord:
    conversation_id: str
    sequence: int
    request_id: str
    action: str
    response: dict[str, object]
    user_input: str | None = None
