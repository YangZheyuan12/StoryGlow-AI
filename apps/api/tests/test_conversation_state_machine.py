from __future__ import annotations

from uuid import uuid4

import pytest

from app.agent.mock_gateway import MockAgentGateway
from app.agent.policies import MAX_FOLLOW_UP_QUESTIONS
from app.schemas import ErrorCode, Question, UIState, UserProfile
from app.services.conversation import ConversationService
from app.services.errors import DomainError
from app.services.repositories import InMemoryConversationRepository


class CountingAgent(MockAgentGateway):
    def __init__(self) -> None:
        self.analyze_calls = 0
        self.follow_up_calls = 0

    async def analyze_turn(
        self,
        answers: list[str],
        *,
        answer_slots: list[str],
        conversation_id: str,
        profile=None,
    ):
        self.analyze_calls += 1
        return await super().analyze_turn(
            answers,
            answer_slots=answer_slots,
            conversation_id=conversation_id,
            profile=profile,
        )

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
        return await super().follow_up_question(
            follow_up_index,
            answers=answers,
            answer_slots=answer_slots,
            analysis=analysis,
            conversation_id=conversation_id,
            profile=profile,
        )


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
    assert agent.analyze_calls == MAX_FOLLOW_UP_QUESTIONS + 1
    assert conversation.question is None
    assert conversation.story_card is not None


@pytest.mark.asyncio
async def test_complete_first_answer_moves_directly_to_review() -> None:
    repository = InMemoryConversationRepository()
    agent = CountingAgent()
    service = ConversationService(repository, agent)
    conversation = await service.create(uuid4())

    conversation = await service.submit_turn(
        conversation.conversation_id,
        request_id=uuid4(),
        expected_version=conversation.version,
        answer=(
            "去年在社区，我决定报名学习舞蹈，后来认识了新朋友，"
            "我觉得特别开心，也更有自信。"
        ),
    )

    assert conversation.ui_state is UIState.REVIEW
    assert conversation.question is None
    assert conversation.story_card is not None
    assert agent.analyze_calls == 1
    assert agent.follow_up_calls == 0


@pytest.mark.asyncio
async def test_next_question_targets_the_first_missing_slot() -> None:
    service = ConversationService(InMemoryConversationRepository(), MockAgentGateway())
    conversation = await service.create(uuid4())

    conversation = await service.submit_turn(
        conversation.conversation_id,
        request_id=uuid4(),
        expected_version=conversation.version,
        answer="去年在社区参加活动，后来认识了几位新朋友。",
    )

    assert conversation.ui_state is UIState.QUESTION
    assert conversation.question is not None
    assert conversation.question.slot.value == "action"


@pytest.mark.asyncio
async def test_sensitive_detail_stops_follow_up_and_requests_review() -> None:
    service = ConversationService(InMemoryConversationRepository(), MockAgentGateway())
    conversation = await service.create(uuid4())

    conversation = await service.submit_turn(
        conversation.conversation_id,
        request_id=uuid4(),
        expected_version=conversation.version,
        answer="我把手机号 13800138000 留给了社区工作人员。",
    )

    assert conversation.ui_state is UIState.REVIEW
    assert "不适合公开的信息" in conversation.message


@pytest.mark.asyncio
async def test_profile_personalizes_opening_and_messages_can_be_restored() -> None:
    repository = InMemoryConversationRepository()
    service = ConversationService(repository, MockAgentGateway())
    profile = UserProfile(ageRange="60–69 岁", gender="女", hobbies=["跳舞"])

    created = await service.create(uuid4(), profile)
    restored = await service.get(created.conversation_id)

    assert "跳舞" in created.question.text
    assert restored.messages == created.messages
    assert restored.messages[0].role.value == "guide"


@pytest.mark.asyncio
async def test_skip_records_refusal_and_moves_to_another_slot() -> None:
    service = ConversationService(InMemoryConversationRepository(), MockAgentGateway())
    conversation = await service.create(uuid4())

    conversation = await service.skip_question(
        conversation.conversation_id,
        request_id=uuid4(),
        expected_version=conversation.version,
    )

    assert conversation.ui_state is UIState.QUESTION
    assert conversation.question is not None
    assert conversation.question.slot.value != "event"
    assert [message.text for message in conversation.messages][-2:] == [
        "这题先跳过。",
        conversation.question.text,
    ]


@pytest.mark.asyncio
async def test_repeated_skips_respect_the_follow_up_limit() -> None:
    service = ConversationService(InMemoryConversationRepository(), MockAgentGateway())
    conversation = await service.create(uuid4())

    while conversation.ui_state is UIState.QUESTION:
        conversation = await service.skip_question(
            conversation.conversation_id,
            request_id=uuid4(),
            expected_version=conversation.version,
        )

    assert conversation.ui_state is UIState.REVIEW
    assert conversation.story_card is not None
    assert conversation.story_card.event == "（待补充具体经历）"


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
