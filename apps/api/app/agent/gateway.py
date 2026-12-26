from __future__ import annotations

from typing import Protocol

from app.agent.contracts import Acknowledgement, AnalyzeTurnData
from app.schemas import Draft, Question, StoryCard, UserProfile


class AgentGateway(Protocol):
    """AI task boundary used by the conversation service.

    The selected implementation can change without changing HTTP routes or response contracts.
    """

    def story_completed(self, conversation_id: str) -> None: ...

    async def opening_question(
        self, *, conversation_id: str, profile: UserProfile | None = None
    ) -> Question: ...

    async def analyze_turn(
        self,
        answers: list[str],
        *,
        answer_slots: list[str],
        conversation_id: str,
        profile: UserProfile | None = None,
        context: dict[str, object] | None = None,
    ) -> AnalyzeTurnData: ...

    async def follow_up_question(
        self,
        follow_up_index: int,
        *,
        answers: list[str],
        answer_slots: list[str],
        analysis: AnalyzeTurnData,
        context: dict[str, object] | None = None,
        conversation_id: str,
        profile: UserProfile | None = None,
    ) -> Question | Acknowledgement: ...

    async def organize_story(self, answers: list[str], *, conversation_id: str) -> StoryCard: ...

    async def verify_draft(
        self,
        story_card: StoryCard,
        content: str,
        *,
        conversation_id: str,
        context: dict[str, object] | None = None,
    ) -> Draft: ...

    async def write_draft(
        self,
        story_card: StoryCard,
        *,
        conversation_id: str,
        context: dict[str, object] | None = None,
    ) -> Draft: ...
