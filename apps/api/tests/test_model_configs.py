import asyncio
import json
from collections.abc import Iterator
from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.core.settings import Settings
from app.main import create_app
from app.services.model_configs import (
    SYSTEM_MODEL_CONFIG_ID,
    InMemoryModelConfigRepository,
    ModelConfigService,
    RuntimeModelConfig,
)

PASSWORD = "correct-horse-9"
API_KEY = "sk-personal-secret-1234"


@pytest.fixture
def model_api() -> Iterator[tuple[TestClient, list[httpx.Request], InMemoryModelConfigRepository]]:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        body = json.loads(request.content)
        if body["model"] == "missing-model":
            return httpx.Response(404, json={"error": {"message": "model not found"}})
        content = "" if body["model"] == "reasoning-model" else "OK"
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-test",
                "choices": [{"message": {"role": "assistant", "content": content}}],
                "usage": {
                    "prompt_tokens": 9,
                    "completion_tokens": 1,
                    "total_tokens": 10,
                },
            },
        )

    repository = InMemoryModelConfigRepository()
    service = ModelConfigService(
        repository,
        encryption_key=Fernet.generate_key().decode(),
        http_transport=httpx.MockTransport(handler),
    )
    settings = Settings(
        _env_file=None,
        app_env="test",
        auth_required=True,
        storage_backend="memory",
        agent_backend="mock",
    )
    with TestClient(create_app(settings=settings, model_config_service=service)) as client:
        yield client, requests, repository


def register(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={"username": f"user_{uuid4().hex[:10]}", "password": PASSWORD},
    )
    assert response.status_code == 201, response.text
    return response.json()


def auth(session: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {session['token']}"}


def model_body(**overrides: object) -> dict[str, object]:
    return {
        "display_name": "我的模型",
        "base_url": "https://models.test/v1/",
        "api_key": API_KEY,
        "model_name": "story-model",
        **overrides,
    }


def create_model(client: TestClient, session: dict, **overrides: object) -> dict:
    response = client.post(
        "/api/v1/me/models",
        json=model_body(**overrides),
        headers=auth(session),
    )
    assert response.status_code == 201, response.text
    return response.json()


def conversation_mutation(version: int, model_config_id: str | None) -> dict[str, object]:
    return {
        "request_id": str(uuid4()),
        "expected_version": version,
        "model_config_id": model_config_id,
    }


def test_model_routes_require_login(model_api) -> None:
    client, _, _ = model_api
    assert client.get("/api/v1/me/models").status_code == 401
    assert client.post("/api/v1/me/models", json=model_body()).status_code == 401


def test_create_list_update_default_and_delete(model_api) -> None:
    client, _, repository = model_api
    session = register(client)
    first = create_model(client, session)

    assert first["base_url"] == "https://models.test/v1"
    assert first["api_key_hint"] == "••••1234"
    assert first["is_default"] is True
    assert API_KEY not in str(first)

    stored = asyncio.run(repository.get(session["user"]["user_id"], first["model_config_id"]))
    assert stored is not None
    assert API_KEY not in stored.api_key_ciphertext

    second = create_model(
        client,
        session,
        display_name="备用模型",
        model_name="backup-model",
    )
    assert second["is_default"] is False

    selected = client.post(
        f"/api/v1/me/models/{second['model_config_id']}/default",
        headers=auth(session),
    )
    assert selected.status_code == 200
    items = client.get("/api/v1/me/models", headers=auth(session)).json()["items"]
    assert [item["model_config_id"] for item in items if item["is_default"]] == [
        second["model_config_id"]
    ]

    updated = client.patch(
        f"/api/v1/me/models/{first['model_config_id']}",
        json={"display_name": "主力写作模型", "api_key": "sk-new-secret-5678"},
        headers=auth(session),
    )
    assert updated.status_code == 200
    assert updated.json()["api_key_hint"] == "••••5678"
    assert "sk-new-secret" not in updated.text

    deleted = client.delete(
        f"/api/v1/me/models/{first['model_config_id']}", headers=auth(session)
    )
    assert deleted.status_code == 204
    assert len(client.get("/api/v1/me/models", headers=auth(session)).json()["items"]) == 1


def test_names_are_unique_and_configs_are_private(model_api) -> None:
    client, _, _ = model_api
    alice, bob = register(client), register(client)
    config = create_model(client, alice)

    duplicate = client.post(
        "/api/v1/me/models", json=model_body(), headers=auth(alice)
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "MODEL_CONFIG_CONFLICT"

    for method, suffix in (("patch", ""), ("post", "/default"), ("post", "/test")):
        response = getattr(client, method)(
            f"/api/v1/me/models/{config['model_config_id']}{suffix}",
            json={"model_name": "stolen"} if method == "patch" else None,
            headers=auth(bob),
        )
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "MODEL_CONFIG_NOT_FOUND"


def test_connection_uses_saved_secret_and_reports_tokens(model_api) -> None:
    client, requests, _ = model_api
    session = register(client)
    config = create_model(client, session)

    response = client.post(
        f"/api/v1/me/models/{config['model_config_id']}/test",
        headers=auth(session),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["duration_ms"] >= 0
    assert {key: value for key, value in body.items() if key != "duration_ms"} == {
        "ok": True,
        "message": "模型连接成功。",
        "model_name": "story-model",
        "prompt_tokens": 9,
        "completion_tokens": 1,
        "total_tokens": 10,
    }
    assert len(requests) == 1
    assert str(requests[0].url) == "https://models.test/v1/chat/completions"
    assert requests[0].headers["Authorization"] == f"Bearer {API_KEY}"
    provider_body = json.loads(requests[0].content)
    assert "temperature" not in provider_body
    assert provider_body["max_tokens"] == 16


def test_connection_accepts_empty_content_from_reasoning_model(model_api) -> None:
    client, _, _ = model_api
    session = register(client)
    config = create_model(client, session, model_name="reasoning-model")

    response = client.post(
        f"/api/v1/me/models/{config['model_config_id']}/test",
        headers=auth(session),
    )

    assert response.status_code == 200, response.text
    assert response.json()["ok"] is True


def test_connection_failure_and_validation_are_clear(model_api) -> None:
    client, _, _ = model_api
    session = register(client)
    config = create_model(client, session, model_name="missing-model")

    failed = client.post(
        f"/api/v1/me/models/{config['model_config_id']}/test",
        headers=auth(session),
    )
    assert failed.status_code == 502
    assert failed.json()["error"]["code"] == "MODEL_CONNECTION_FAILED"

    bad_url = client.post(
        "/api/v1/me/models",
        json=model_body(base_url="models.test/v1"),
        headers=auth(session),
    )
    assert bad_url.status_code == 422
    assert client.patch(
        f"/api/v1/me/models/{config['model_config_id']}", json={}, headers=auth(session)
    ).status_code == 422


def test_account_model_writes_are_disabled_in_the_application() -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        auth_required=True,
        storage_backend="memory",
        agent_backend="mock",
        model_config_encryption_key="",
    )
    with TestClient(create_app(settings=settings)) as client:
        session = register(client)
        assert client.get("/api/v1/me", headers=auth(session)).status_code == 200
        response = client.post(
            "/api/v1/me/models", json=model_body(), headers=auth(session)
        )
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "ACTION_NOT_ALLOWED"


def test_conversations_inherit_and_can_switch_models(model_api) -> None:
    client, _, _ = model_api
    session = register(client)
    first = create_model(client, session)
    second = create_model(
        client,
        session,
        display_name="备用模型",
        model_name="backup-model",
    )

    inherited = client.post(
        "/api/v1/conversations",
        json={"request_id": str(uuid4())},
        headers=auth(session),
    )
    assert inherited.status_code == 201, inherited.text
    conversation = inherited.json()
    assert conversation["model_config_id"] == first["model_config_id"]

    switched = client.patch(
        f"/api/v1/conversations/{conversation['conversation_id']}/model",
        json=conversation_mutation(conversation["version"], second["model_config_id"]),
        headers=auth(session),
    )
    assert switched.status_code == 200, switched.text
    conversation = switched.json()
    assert conversation["model_config_id"] == second["model_config_id"]
    assert conversation["version"] == 2

    restored = client.get(
        f"/api/v1/conversations/{conversation['conversation_id']}",
        headers=auth(session),
    )
    assert restored.json()["model_config_id"] == second["model_config_id"]

    cleared = client.patch(
        f"/api/v1/conversations/{conversation['conversation_id']}/model",
        json=conversation_mutation(conversation["version"], None),
        headers=auth(session),
    )
    assert cleared.status_code == 200
    assert cleared.json()["model_config_id"] is None


def test_explicit_model_selection_is_private_and_requires_enabled_config(model_api) -> None:
    client, _, _ = model_api
    alice, bob = register(client), register(client)
    config = create_model(client, alice)

    private = client.post(
        "/api/v1/conversations",
        json={
            "request_id": str(uuid4()),
            "model_config_id": config["model_config_id"],
        },
        headers=auth(bob),
    )
    assert private.status_code == 404
    assert private.json()["error"]["code"] == "MODEL_CONFIG_NOT_FOUND"

    disabled = client.patch(
        f"/api/v1/me/models/{config['model_config_id']}",
        json={"enabled": False},
        headers=auth(alice),
    )
    assert disabled.status_code == 200
    rejected = client.post(
        "/api/v1/conversations",
        json={
            "request_id": str(uuid4()),
            "model_config_id": config["model_config_id"],
        },
        headers=auth(alice),
    )
    assert rejected.status_code == 409
    assert rejected.json()["error"]["code"] == "ACTION_NOT_ALLOWED"


def test_server_model_disables_user_managed_models_and_keeps_conversation_fk_empty() -> None:
    runtime = RuntimeModelConfig(
        model_config_id=SYSTEM_MODEL_CONFIG_ID,
        base_url="https://provider.test/v1",
        api_key="sk-server-only",
        model_name="shared-story-model",
        json_mode=True,
        timeout_seconds=120,
    )
    settings = Settings(
        _env_file=None,
        app_env="test",
        auth_required=True,
        storage_backend="memory",
        agent_backend="mock",
        system_model_api_url=runtime.base_url,
        system_model_api_key=runtime.api_key,
        system_model_name=runtime.model_name,
        model_proxy_enabled=True,
        model_proxy_signing_key="test-signing-key-with-more-than-32-bytes",
    )

    with TestClient(create_app(settings=settings)) as client:
        session = register(client)
        assert client.get("/api/v1/me/models", headers=auth(session)).json() == {
            "items": []
        }
        rejected = client.post(
            "/api/v1/me/models", json=model_body(), headers=auth(session)
        )
        assert rejected.status_code == 403
        assert rejected.json()["error"]["code"] == "ACTION_NOT_ALLOWED"

        created = client.post(
            "/api/v1/conversations",
            json={"request_id": str(uuid4())},
            headers=auth(session),
        )
        assert created.status_code == 201
        assert created.json()["model_config_id"] is None
        conversation_service = client.app.state.conversation_service
        stored = asyncio.run(
            conversation_service.repository.get(created.json()["conversation_id"])
        )
        assert stored is not None
        context = conversation_service._context(stored)
        assert context["__model_user_id"] == session["user"]["user_id"]
        assert context["__model_config_id"] == SYSTEM_MODEL_CONFIG_ID

        resolved = asyncio.run(
            client.app.state.model_config_service.resolve_runtime(
                "u_any_registered_user", SYSTEM_MODEL_CONFIG_ID
            )
        )
        assert resolved.model_name == runtime.model_name
        assert resolved.api_key == runtime.api_key
