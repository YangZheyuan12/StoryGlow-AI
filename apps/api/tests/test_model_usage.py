import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.settings import Settings
from app.main import create_app
from app.services.entities import ModelRun
from app.services.model_runs import InMemoryModelRunRepository, ModelUsageService


def _register(client: TestClient, username: str) -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={"username": username, "password": "correct-horse-9"},
    )
    assert response.status_code == 201
    return response.json()


def _auth(session: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {session['token']}"}


def test_model_usage_is_scoped_and_returns_account_and_conversation_totals() -> None:
    runs = InMemoryModelRunRepository()
    settings = Settings(
        _env_file=None,
        app_env="test",
        auth_required=True,
        storage_backend="memory",
        agent_backend="mock",
    )
    with TestClient(
        create_app(settings=settings, model_usage_service=ModelUsageService(runs))
    ) as client:
        alice = _register(client, f"alice_{uuid4().hex[:8]}")
        bob = _register(client, f"bob_{uuid4().hex[:8]}")
        alice_id = alice["user"]["user_id"]
        bob_id = bob["user"]["user_id"]
        now = datetime.now(UTC)
        for index, values in enumerate(
            (
                (alice_id, "c_one", "succeeded", 10, 4, 14),
                (alice_id, "c_one", "failed", None, None, None),
                (alice_id, "c_two", "succeeded", 20, 6, 26),
                (bob_id, "c_private", "succeeded", 99, 1, 100),
            )
        ):
            user_id, conversation_id, status, prompt, completion, total = values
            run = ModelRun(
                model_run_id=f"mr_{index}",
                user_id=user_id,
                conversation_id=conversation_id,
                workflow_run_id=f"wr_{index}",
                request_id=None,
                task="write_draft",
                model_config_id="mc_test",
                model_name="story-model",
                status=status,
                prompt_tokens=prompt,
                completion_tokens=completion,
                total_tokens=total,
                duration_ms=120,
                error_code="provider_timeout" if status == "failed" else None,
                request_payload={
                    "messages": [
                        {"role": "user", "content": f"story request {index}"}
                    ]
                },
                response_payload=(
                    {"content": f'{{"result":"story {index}"}}'}
                    if status == "succeeded"
                    else {"body": {"error": "private provider detail"}}
                ),
                created_at=now + timedelta(seconds=index),
            )
            assert asyncio.run(runs.create(run)) is True

        response = client.get(
            "/api/v1/me/model-usage?conversation_id=c_one&limit=10",
            headers=_auth(alice),
        )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["account"] == {
        "run_count": 3,
        "succeeded_count": 2,
        "failed_count": 1,
        "prompt_tokens": 30,
        "completion_tokens": 10,
        "total_tokens": 40,
    }
    assert body["conversation"] == {
        "run_count": 2,
        "succeeded_count": 1,
        "failed_count": 1,
        "prompt_tokens": 10,
        "completion_tokens": 4,
        "total_tokens": 14,
    }
    assert body["total"] == 2
    assert [item["model_run_id"] for item in body["items"]] == ["mr_1", "mr_0"]
    assert body["items"][0]["response_content"] is None
    assert body["items"][1]["request_messages"][0]["content"] == "story request 0"
    assert "c_private" not in response.text
    assert "private provider detail" not in response.text


def test_model_usage_requires_login() -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        auth_required=True,
        storage_backend="memory",
        agent_backend="mock",
    )
    with TestClient(create_app(settings=settings)) as client:
        response = client.get("/api/v1/me/model-usage")
    assert response.status_code == 401
