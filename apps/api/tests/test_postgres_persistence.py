from __future__ import annotations

import asyncio
import os
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select

from app.agent.mock_gateway import MockAgentGateway
from app.db import (
    PostgresConversationRepository,
    create_database_engine,
    create_session_factory,
)
from app.models import ConversationModel, InteractionModel
from app.schemas import ConversationResponse, ErrorCode, Question, StoryCard, UserProfile
from app.services.conversation import ConversationService
from app.services.errors import DomainError

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not TEST_DATABASE_URL,
        reason="TEST_DATABASE_URL must point to a migrated PostgreSQL database",
    ),
]


class BarrierAgent(MockAgentGateway):
    """Hold both writers until they have read the same conversation version."""

    def __init__(self) -> None:
        self.calls = 0
        self.ready = asyncio.Event()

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
        self.calls += 1
        if self.calls == 2:
            self.ready.set()
        await asyncio.wait_for(self.ready.wait(), timeout=2)
        return await super().follow_up_question(
            follow_up_index,
            answers=answers,
            answer_slots=answer_slots,
            analysis=analysis,
            conversation_id=conversation_id,
            profile=profile,
        )


@pytest.mark.asyncio
async def test_restart_restores_latest_confirmed_story_card() -> None:
    assert TEST_DATABASE_URL is not None
    engine = create_database_engine(TEST_DATABASE_URL)
    session_factory = create_session_factory(engine)
    conversation_id: str | None = None
    try:
        creation_request_id = uuid4()
        first_service = ConversationService(
            PostgresConversationRepository(session_factory), MockAgentGateway()
        )
        profile = UserProfile(ageRange="55-64", gender="女", hobbies=["跳舞", "旅行"])
        conversation = await first_service.create(creation_request_id, profile)
        conversation_id = conversation.conversation_id

        duplicate_create_service = ConversationService(
            PostgresConversationRepository(session_factory), MockAgentGateway()
        )
        duplicate = await duplicate_create_service.create(creation_request_id)
        assert duplicate.conversation_id == conversation_id

        conversation = await first_service.submit_turn(
            conversation_id,
            request_id=uuid4(),
            expected_version=conversation.version,
            answer="退休后，我第一次参加了社区舞蹈队。",
        )
        conversation = await first_service.organize(
            conversation_id,
            request_id=uuid4(),
            expected_version=conversation.version,
        )
        latest_card = StoryCard(
            title="重启后仍在的故事",
            event="这是最后确认过的版本。",
            action="我认真核对了故事卡。",
            result="服务重启后仍然恢复了它。",
            feeling="很安心。",
        )
        conversation = await first_service.update_story_card(
            conversation_id,
            request_id=uuid4(),
            expected_version=conversation.version,
            story_card=latest_card,
        )
        conversation = await first_service.confirm_story_card(
            conversation_id,
            request_id=uuid4(),
            expected_version=conversation.version,
        )

        restarted_service = ConversationService(
            PostgresConversationRepository(session_factory), MockAgentGateway()
        )
        restored = await restarted_service.get(conversation_id)
        generated = await restarted_service.generate_draft(
            conversation_id,
            request_id=uuid4(),
            expected_version=restored.version,
        )
        second_restarted_service = ConversationService(
            PostgresConversationRepository(session_factory), MockAgentGateway()
        )
        restored_after_draft = await second_restarted_service.get(conversation_id)

        stored = await PostgresConversationRepository(session_factory).get(conversation_id)
        assert stored is not None
        assert stored.profile == profile
        assert [message.text for message in restored.messages if message.role == "user"] == [
            "退休后，我第一次参加了社区舞蹈队。"
        ]
        assert restored.story_card == latest_card
        assert generated.draft is not None
        assert latest_card.event in generated.draft.content
        assert restored_after_draft.draft == generated.draft
        async with session_factory() as session:
            interaction_count = await session.scalar(
                select(func.count())
                .select_from(InteractionModel)
                .where(InteractionModel.conversation_id == conversation_id)
            )
        assert interaction_count == 6
    finally:
        if conversation_id is not None:
            async with session_factory() as session, session.begin():
                await session.execute(
                    delete(ConversationModel).where(ConversationModel.id == conversation_id)
                )
        await engine.dispose()


@pytest.mark.asyncio
async def test_concurrent_version_conflict_rolls_back_interaction_transaction() -> None:
    assert TEST_DATABASE_URL is not None
    engine = create_database_engine(TEST_DATABASE_URL)
    session_factory = create_session_factory(engine)
    conversation_id: str | None = None
    try:
        repository = PostgresConversationRepository(session_factory)
        agent = BarrierAgent()
        creator = ConversationService(repository, agent)
        conversation = await creator.create(uuid4())
        conversation_id = conversation.conversation_id

        first_service = ConversationService(repository, agent)
        second_service = ConversationService(repository, agent)
        results = await asyncio.gather(
            first_service.submit_turn(
                conversation_id,
                request_id=uuid4(),
                expected_version=conversation.version,
                answer="并发回答 A",
            ),
            second_service.submit_turn(
                conversation_id,
                request_id=uuid4(),
                expected_version=conversation.version,
                answer="并发回答 B",
            ),
            return_exceptions=True,
        )

        successes = [result for result in results if isinstance(result, ConversationResponse)]
        failures = [result for result in results if isinstance(result, DomainError)]
        assert len(successes) == 1
        assert len(failures) == 1
        assert failures[0].code is ErrorCode.VERSION_CONFLICT

        async with session_factory() as session:
            stored = await session.get(ConversationModel, conversation_id)
            interaction_count = await session.scalar(
                select(func.count())
                .select_from(InteractionModel)
                .where(InteractionModel.conversation_id == conversation_id)
            )

        assert stored is not None
        assert stored.version == 2
        assert len(stored.answers) == 1
        assert interaction_count == 2
    finally:
        if conversation_id is not None:
            async with session_factory() as session, session.begin():
                await session.execute(
                    delete(ConversationModel).where(ConversationModel.id == conversation_id)
                )
        await engine.dispose()
