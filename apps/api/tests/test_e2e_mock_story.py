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

        for answer in FIXED_STORY["answers"]:
            response = client.post(
                f"/api/v1/conversations/{conversation.conversation_id}/turns",
                json={**_mutation(conversation.version), "answer": answer},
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
    assert all(answer in conversation.draft.content for answer in FIXED_STORY["answers"])
