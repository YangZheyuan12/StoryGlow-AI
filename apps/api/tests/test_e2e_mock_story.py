from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core import Settings
from app.main import create_app
from app.schemas import ConversationResponse

ROOT_DIR = Path(__file__).resolve().parents[3]
FIXED_STORY = json.loads(
    (ROOT_DIR / "content" / "examples" / "retirement-dance.json").read_text(
        encoding="utf-8"
    )
)


def _mutation(version: int) -> dict[str, object]:
    return {"request_id": str(uuid4()), "expected_version": version}


@pytest.mark.e2e
def test_fixed_story_runs_from_creation_through_draft_in_mock_mode() -> None:
    settings = Settings(
        storage_backend="memory",
        agent_backend="mock",
        _env_file=None,
    )
    with TestClient(create_app(settings=settings)) as client:
        response = client.post(
            "/api/v1/conversations",
            json={"request_id": str(uuid4())},
        )
        conversation = ConversationResponse.model_validate(response.json())

        answers = FIXED_STORY["answers"]
        answers_by_slot = {
            "event": answers[0],
            "scene": "这件事发生在退休后的社区活动室。",
            "action": answers[1],
            "result": answers[2],
            "feeling": answers[3],
        }
        submitted_answers: list[str] = []
        while conversation.question is not None:
            answer = answers_by_slot[conversation.question.slot.value]
            submitted_answers.append(answer)
            response = client.post(
                f"/api/v1/conversations/{conversation.conversation_id}/turns",
                json={**_mutation(conversation.version), "answer": answer},
            )
            assert response.status_code == 200
            conversation = ConversationResponse.model_validate(response.json())

        assert "预计可整理成约" in conversation.message

        response = client.post(
            f"/api/v1/conversations/{conversation.conversation_id}/organize",
            json=_mutation(conversation.version),
        )
        assert response.status_code == 200
        conversation = ConversationResponse.model_validate(response.json())

        response = client.post(
            f"/api/v1/conversations/{conversation.conversation_id}/story-card/confirm",
            json=_mutation(conversation.version),
        )
        conversation = ConversationResponse.model_validate(response.json())
        response = client.post(
            f"/api/v1/conversations/{conversation.conversation_id}/draft",
            json=_mutation(conversation.version),
        )
        conversation = ConversationResponse.model_validate(response.json())

    assert response.status_code == 200
    assert conversation.draft is not None
    assert conversation.draft.verification.status == "passed"
    assert all(answer in conversation.draft.content for answer in submitted_answers)
