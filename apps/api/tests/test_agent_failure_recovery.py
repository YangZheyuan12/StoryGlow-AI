from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.agent.errors import DifyRequestError
from app.agent.mock_gateway import MockAgentGateway
from app.main import create_app
from app.schemas import ErrorCode, Question
from app.services.conversation import ConversationService
from app.services.errors import DomainError
from app.services.repositories import InMemoryConversationRepository


class FailingFollowUpAgent(MockAgentGateway):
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
        del follow_up_index, answers, answer_slots, analysis, conversation_id, profile
        raise DifyRequestError("timeout", "Dify workflow timed out")


@pytest.mark.asyncio
async def test_agent_failure_keeps_conversation_at_previous_version() -> None:
    repository = InMemoryConversationRepository()
    service = ConversationService(repository, FailingFollowUpAgent())
    conversation = await service.create(uuid4())

    with pytest.raises(DomainError) as caught:
        await service.submit_turn(
            conversation.conversation_id,
            request_id=uuid4(),
            expected_version=conversation.version,
            answer="我第一次参加社区活动。",
        )

    restored = await repository.get(conversation.conversation_id)
    assert caught.value.code is ErrorCode.DIFY_UNAVAILABLE
    assert caught.value.retryable is True
    assert restored is not None
    assert restored.version == 1
    assert restored.answers == []
    assert restored.answer_slots == []


def test_agent_failure_maps_to_retryable_api_error() -> None:
    repository = InMemoryConversationRepository()
    service = ConversationService(repository, FailingFollowUpAgent())

    with TestClient(create_app(service)) as client:
        created = client.post(
            "/api/v1/conversations", json={"request_id": str(uuid4())}
        ).json()
        response = client.post(
            f"/api/v1/conversations/{created['conversation_id']}/turns",
            headers={"X-Request-ID": "frontend-dify-error"},
            json={
                "request_id": str(uuid4()),
                "expected_version": created["version"],
                "answer": "我第一次参加社区活动。",
            },
        )
        restored = client.get(f"/api/v1/conversations/{created['conversation_id']}")

    assert response.status_code == 503
    assert response.headers["X-Request-ID"] == "frontend-dify-error"
    assert response.json()["error"] == {
        "code": "DIFY_UNAVAILABLE",
        "message": "AI 服务暂时无法完成这一步，请稍后重试。",
        "retryable": True,
        "request_id": "frontend-dify-error",
        "details": {"reason": "timeout"},
    }
    assert restored.status_code == 200
    assert restored.json()["version"] == created["version"]
