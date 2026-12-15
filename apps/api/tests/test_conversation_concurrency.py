import asyncio
from uuid import uuid4

import pytest

from app.agent.mock_gateway import MockAgentGateway
from app.schemas import Question
from app.services.conversation import ConversationService
from app.services.repositories import InMemoryConversationRepository


class CountingMockAgent(MockAgentGateway):
    def __init__(self) -> None:
        self.follow_up_calls = 0

    async def follow_up_question(
        self,
        follow_up_index: int,
        *,
        answers: list[str],
        answer_slots: list[str],
        analysis,
        conversation_id: str,
        profile=None,
    ) -> Question:
        self.follow_up_calls += 1
        await asyncio.sleep(0.01)
        return await super().follow_up_question(
            follow_up_index,
            answers=answers,
            answer_slots=answer_slots,
            analysis=analysis,
            conversation_id=conversation_id,
            profile=profile,
        )


@pytest.mark.asyncio
async def test_concurrent_duplicate_request_runs_agent_once() -> None:
    agent = CountingMockAgent()
    service = ConversationService(InMemoryConversationRepository(), agent)
    conversation = await service.create(uuid4())
    request_id = uuid4()

    first, second = await asyncio.gather(
        service.submit_turn(
            conversation.conversation_id,
            request_id=request_id,
            expected_version=conversation.version,
            answer="我第一次参加社区活动。",
        ),
        service.submit_turn(
            conversation.conversation_id,
            request_id=request_id,
            expected_version=conversation.version,
            answer="我第一次参加社区活动。",
        ),
    )

    assert first == second
    assert first.version == 2
    assert agent.follow_up_calls == 1
