from __future__ import annotations

from uuid import uuid4

import pytest

from app.agent.mock_gateway import MockAgentGateway
from app.agent.policies import MAX_FOLLOW_UP_QUESTIONS
from app.schemas import ErrorCode, Question, UIState
from app.services.conversation import ConversationService
from app.services.errors import DomainError
from app.services.repositories import InMemoryConversationRepository


class CountingAgent(MockAgentGateway):
    def __init__(self) -> None:
        self.follow_up_calls = 0
        self.organize_calls = 0

    async def follow_up_question(
        self,
        follow_up_index: int,
        *,
        answers: list[str],
        conversation_id: str,
    ) -> Question:
        self.follow_up_calls += 1
        return await super().follow_up_question(
            follow_up_index,
            answers=answers,
            conversation_id=conversation_id,
        )

    async def organize_story(self, answers: list[str], *, conversation_id: str):
        self.organize_calls += 1
        return await super().organize_story(answers, conversation_id=conversation_id)


@pytest.mark.asyncio
async def test_question_state_allows_exactly_three_follow_up_questions() -> None:
    repository = InMemoryConversationRepository()
    agent = CountingAgent()
    service = ConversationService(repository, agent)
    conversation = await service.create(uuid4())

    for index in range(MAX_FOLLOW_UP_QUESTIONS + 1):
        conversation = await service.submit_turn(
            conversation.conversation_id,
            request_id=uuid4(),
            expected_version=conversation.version,
            answer=f"固定故事答案 {index + 1}",
        )
        expected_state = (
            UIState.QUESTION if index < MAX_FOLLOW_UP_QUESTIONS else UIState.REVIEW
        )
        assert conversation.ui_state is expected_state

    assert agent.follow_up_calls == MAX_FOLLOW_UP_QUESTIONS
    assert agent.organize_calls == 1
    assert conversation.question is None
    assert conversation.story_card is not None


@pytest.mark.asyncio
async def test_version_conflict_does_not_mutate_state_or_call_agent() -> None:
    repository = InMemoryConversationRepository()
    agent = CountingAgent()
    service = ConversationService(repository, agent)
    conversation = await service.create(uuid4())

    with pytest.raises(DomainError) as caught:
        await service.submit_turn(
            conversation.conversation_id,
            request_id=uuid4(),
            expected_version=conversation.version + 1,
            answer="这段内容不应被写入。",
        )

    restored = await repository.get(conversation.conversation_id)
    assert caught.value.code is ErrorCode.VERSION_CONFLICT
    assert restored is not None
    assert restored.version == conversation.version
    assert restored.answers == []
    assert agent.follow_up_calls == 0
