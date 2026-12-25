import os
from collections.abc import Iterator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.settings import Settings
from app.main import create_app

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")
PASSWORD = "correct-horse-9"


@pytest.fixture(
    params=[
        "memory",
        pytest.param(
            "postgres",
            marks=pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL is not set"),
        ),
    ]
)
def client(request: pytest.FixtureRequest) -> Iterator[TestClient]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        auth_required=True,
        storage_backend=request.param,
        agent_backend="mock",
        free_generations_per_device=1,
        database_url=TEST_DATABASE_URL or Settings(_env_file=None).database_url,
    )
    with TestClient(create_app(settings=settings)) as test_client:
        yield test_client


@pytest.fixture
def device_a() -> str:
    return f"device-a-{uuid4().hex}"


@pytest.fixture
def device_b() -> str:
    return f"device-b-{uuid4().hex}"


def new_user(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={"username": f"user_{uuid4().hex[:10]}", "password": PASSWORD},
    )
    assert response.status_code == 201, response.text
    return response.json()


def headers(session: dict, device: str | None) -> dict[str, str]:
    result = {"Authorization": f"Bearer {session['token']}"}
    if device:
        result["X-Device-Id"] = device
    return result


def mutation(version: int) -> dict[str, object]:
    return {"request_id": str(uuid4()), "expected_version": version}


def confirmed_conversation(client: TestClient, session: dict, device: str | None) -> dict:
    """Walk a conversation up to the point where a draft can be generated."""
    h = headers(session, device)
    conversation = client.post(
        "/api/v1/conversations", json={"request_id": str(uuid4())}, headers=h
    ).json()
    cid = conversation["conversation_id"]
    for path, extra in [
        ("turns", {"answer": "退休后，我第一次参加了社区舞蹈队。"}),
        ("organize", {}),
        ("story-card/confirm", {}),
    ]:
        response = client.post(
            f"/api/v1/conversations/{cid}/{path}",
            json={**mutation(conversation["version"]), **extra},
            headers=h,
        )
        assert response.status_code == 200, response.text
        conversation = response.json()
    return conversation


def generate(client: TestClient, session: dict, device: str | None, conversation: dict):
    return client.post(
        f"/api/v1/conversations/{conversation['conversation_id']}/draft",
        json=mutation(conversation["version"]),
        headers=headers(session, device),
    )


def test_registered_users_have_unlimited_story_generation(client: TestClient, device_a: str) -> None:
    session = new_user(client)
    first = confirmed_conversation(client, session, device_a)
    second = confirmed_conversation(client, session, device_a)

    assert client.get("/api/v1/me/quota", headers=headers(session, device_a)).json() == {
        "limit": 0, "used": 0, "remaining": 0, "unlimited": True,
    }

    assert generate(client, session, device_a, first).status_code == 200
    assert generate(client, session, device_a, second).status_code == 200


def test_unlimited_generation_does_not_require_a_device_id(client: TestClient, device_a: str) -> None:
    session = new_user(client)
    conversation = confirmed_conversation(client, session, device_a)
    assert generate(client, session, None, conversation).status_code == 200
    assert client.get("/api/v1/me/quota", headers=headers(session, None)).json()[
        "unlimited"
    ] is True
