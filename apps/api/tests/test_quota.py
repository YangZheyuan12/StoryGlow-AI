import asyncio
import os
from collections.abc import Iterator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.settings import Settings
from app.main import create_app
from app.services.accounts import AccountService, InMemoryAccountRepository
from app.services.repositories import InMemoryConversationRepository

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


def test_first_draft_is_free_and_second_story_is_blocked(client: TestClient, device_a: str, device_b: str) -> None:
    session = new_user(client)
    first = confirmed_conversation(client, session, device_a)
    second = confirmed_conversation(client, session, device_a)

    assert client.get("/api/v1/me/quota", headers=headers(session, device_a)).json() == {
        "limit": 1, "used": 0, "remaining": 1, "unlimited": False,
    }

    done = generate(client, session, device_a, first)
    assert done.status_code == 200
    assert client.get("/api/v1/me/quota", headers=headers(session, device_a)).json()["remaining"] == 0

    blocked = generate(client, session, device_a, second)
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "QUOTA_EXCEEDED"

    # The rejected attempt did not change the conversation, so nothing was half-written.
    state = client.get(
        f"/api/v1/conversations/{second['conversation_id']}", headers=headers(session, device_a)
    ).json()
    assert state["draft"] is None and state["version"] == second["version"]


def test_regenerating_the_same_story_is_free(client: TestClient, device_a: str, device_b: str) -> None:
    session = new_user(client)
    conversation = confirmed_conversation(client, session, device_a)
    drafted = generate(client, session, device_a, conversation).json()

    again = generate(client, session, device_a, drafted)
    assert again.status_code == 200
    assert client.get("/api/v1/me/quota", headers=headers(session, device_a)).json()["used"] == 1


def test_allowance_is_per_device_and_per_account(client: TestClient, device_a: str, device_b: str) -> None:
    alice, bob = new_user(client), new_user(client)
    assert generate(client, alice, device_a, confirmed_conversation(client, alice, device_a)).status_code == 200

    # A different account on the same device gets nothing extra.
    same_device = generate(client, bob, device_a, confirmed_conversation(client, bob, device_a))
    assert same_device.status_code == 403

    # The same account on a new device is also blocked.
    new_device = generate(client, alice, device_b, confirmed_conversation(client, alice, device_b))
    assert new_device.status_code == 403

    # A fresh account on a fresh device still has its own free generation.
    fresh = generate(client, bob, device_b, confirmed_conversation(client, bob, device_b))
    assert fresh.status_code == 200


def test_device_id_is_required_and_validated(client: TestClient, device_a: str, device_b: str) -> None:
    session = new_user(client)
    conversation = confirmed_conversation(client, session, device_a)
    for bad in (None, "short", "bad chars!!!!!!!!!!!!!"):
        response = generate(client, session, bad, conversation)
        assert response.status_code == 422, bad
        assert response.json()["error"]["code"] == "INPUT_MISSING"


def test_deleting_the_account_does_not_reset_the_device_allowance(client: TestClient, device_a: str, device_b: str) -> None:
    session = new_user(client)
    generate(client, session, device_a, confirmed_conversation(client, session, device_a))
    deleted = client.post(
        "/api/v1/me/delete", json={"password": PASSWORD}, headers=headers(session, device_a)
    )
    assert deleted.status_code == 204

    fresh = new_user(client)
    blocked = generate(client, fresh, device_a, confirmed_conversation(client, fresh, device_a))
    assert blocked.status_code == 403


def test_admin_has_unlimited_quota_and_does_not_need_device_id() -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        auth_required=True,
        storage_backend="memory",
        agent_backend="mock",
        free_generations_per_device=1,
    )
    account_repository = InMemoryAccountRepository()
    accounts = AccountService(account_repository, InMemoryConversationRepository())
    with TestClient(create_app(settings=settings, account_service=accounts)) as client:
        session = new_user(client)
        user = asyncio.run(account_repository.get_user(session["user"]["user_id"]))
        assert user is not None
        user.is_admin = True
        asyncio.run(account_repository.update_user(user))

        assert client.get("/api/v1/me", headers=headers(session, None)).json()["is_admin"] is True
        assert client.get("/api/v1/me/quota", headers=headers(session, None)).json() == {
            "limit": 0,
            "used": 0,
            "remaining": 0,
            "unlimited": True,
        }

        first = confirmed_conversation(client, session, None)
        second = confirmed_conversation(client, session, None)
        assert generate(client, session, None, first).status_code == 200
        assert generate(client, session, None, second).status_code == 200
