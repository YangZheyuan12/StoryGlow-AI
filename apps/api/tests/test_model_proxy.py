import asyncio
import json
from collections.abc import Iterator
from datetime import UTC, datetime

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.agent.contracts import WorkflowTask
from app.core.settings import Settings
from app.main import create_app
from app.schemas import ModelProxyRequest
from app.services.entities import User
from app.services.errors import DomainError
from app.services.model_configs import (
    SYSTEM_MODEL_CONFIG_ID,
    InMemoryModelConfigRepository,
    ModelConfigService,
    RuntimeModelConfig,
)
from app.services.model_proxy import ModelProxyService, ModelRunTokenCodec
from app.services.model_runs import InMemoryModelRunRepository

API_KEY = "sk-runtime-secret-1234"


@pytest.fixture
def proxy_api() -> Iterator[
    tuple[
        TestClient,
        ModelRunTokenCodec,
        InMemoryModelRunRepository,
        list[httpx.Request],
        str,
    ]
]:
    provider_requests: list[httpx.Request] = []

    def provider(request: httpx.Request) -> httpx.Response:
        provider_requests.append(request)
        body = json.loads(request.content)
        if body["messages"][-1]["content"] == "rate limit":
            return httpx.Response(429, json={"error": {"message": "limited"}})
        if body["messages"][-1]["content"] == "insufficient balance":
            return httpx.Response(402, json={"error": {"message": "insufficient balance"}})
        if body["messages"][-1]["content"] == "timeout":
            raise httpx.ReadTimeout("provider timed out", request=request)
        if (
            body["messages"][-1]["content"] == "temperature restricted"
            and "temperature" in body
        ):
            return httpx.Response(
                400,
                json={
                    "error": {
                        "message": "invalid temperature: only 1 is allowed for this model"
                    }
                },
            )
        if body["messages"][-1]["content"] == "bad json":
            content = "not-json"
        else:
            content = '{"answer":"完成"}'
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-proxy-test",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": content},
                    }
                ],
                "usage": {
                    "prompt_tokens": 12,
                    "completion_tokens": 5,
                    "total_tokens": 17,
                },
            },
        )

    configs = ModelConfigService(
        InMemoryModelConfigRepository(),
        encryption_key=Fernet.generate_key().decode(),
    )
    user = User(
        user_id="u_proxy_test",
        username="proxy_test",
        password_hash="unused",
        display_name="Proxy Test",
        created_at=datetime.now(UTC),
    )
    config = asyncio.run(
        configs.create(
            user,
            display_name="运行模型",
            base_url="https://provider.test/v1",
            api_key=API_KEY,
            model_name="story-model",
            json_mode=True,
            timeout_seconds=30,
            is_default=True,
            enabled=True,
        )
    )
    runs = InMemoryModelRunRepository()
    codec = ModelRunTokenCodec("test-signing-key-with-more-than-32-bytes")
    proxy = ModelProxyService(
        configs,
        runs,
        codec,
        http_transport=httpx.MockTransport(provider),
    )
    settings = Settings(
        _env_file=None,
        app_env="test",
        storage_backend="memory",
        agent_backend="mock",
        model_proxy_signing_key="test-signing-key-with-more-than-32-bytes",
    )
    with TestClient(
        create_app(
            settings=settings,
            model_config_service=configs,
            model_proxy_service=proxy,
        )
    ) as client:
        yield client, codec, runs, provider_requests, config.model_config_id


def issue(codec: ModelRunTokenCodec, model_config_id: str, suffix: str) -> str:
    return codec.issue(
        user_id="u_proxy_test",
        conversation_id="c_proxy_test",
        workflow_run_id=f"wr_{suffix}",
        task=WorkflowTask.WRITE_DRAFT,
        model_config_id=model_config_id,
    )


def proxy_request(content: str = "write") -> dict[str, object]:
    return {
        "messages": [
            {"role": "system", "content": "Return JSON."},
            {"role": "user", "content": content},
        ],
        "temperature": 0.2,
        "max_tokens": 500,
    }


@pytest.mark.parametrize(
    ("task", "expected"),
    (
        (WorkflowTask.ANALYZE_TURN, {"thinking": {"type": "disabled"}}),
        (WorkflowTask.COMPOSE_QUESTION, {"thinking": {"type": "disabled"}}),
        (WorkflowTask.WRITE_DRAFT, {"thinking": {"type": "disabled"}}),
        (WorkflowTask.VERIFY_DRAFT, {"reasoning_effort": "low"}),
    ),
)
def test_official_deepseek_uses_task_appropriate_thinking_mode(
    task: WorkflowTask, expected: dict[str, object]
) -> None:
    runtime = RuntimeModelConfig(
        model_config_id="mc_deepseek",
        base_url="https://api.deepseek.com",
        api_key="secret",
        model_name="deepseek-flash",
        json_mode=True,
        timeout_seconds=60,
    )
    request = ModelProxyRequest.model_validate(proxy_request())

    payload = ModelProxyService._provider_payload(runtime, request, task)

    assert {key: payload[key] for key in expected} == expected
    unexpected = {"thinking", "reasoning_effort"} - expected.keys()
    assert unexpected.isdisjoint(payload)


def test_non_deepseek_provider_does_not_receive_thinking_extensions() -> None:
    runtime = RuntimeModelConfig(
        model_config_id="mc_other",
        base_url="https://provider.test/v1",
        api_key="secret",
        model_name="story-model",
        json_mode=True,
        timeout_seconds=60,
    )
    request = ModelProxyRequest.model_validate(proxy_request())

    payload = ModelProxyService._provider_payload(
        runtime, request, WorkflowTask.WRITE_DRAFT
    )

    assert "thinking" not in payload
    assert "reasoning_effort" not in payload


def test_shared_server_model_run_does_not_require_a_user_config_foreign_key() -> None:
    runtime = RuntimeModelConfig(
        model_config_id=SYSTEM_MODEL_CONFIG_ID,
        base_url="https://provider.test/v1",
        api_key="sk-server-only",
        model_name="shared-story-model",
        json_mode=True,
        timeout_seconds=60,
    )
    configs = ModelConfigService(
        InMemoryModelConfigRepository(),
        encryption_key="",
        server_runtime=runtime,
    )
    runs = InMemoryModelRunRepository()
    codec = ModelRunTokenCodec("test-signing-key-with-more-than-32-bytes")

    def provider(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-shared",
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": '{"answer":"完成"}'},
                    }
                ],
                "usage": {"prompt_tokens": 2, "completion_tokens": 1, "total_tokens": 3},
            },
        )

    proxy = ModelProxyService(
        configs,
        runs,
        codec,
        http_transport=httpx.MockTransport(provider),
    )
    token = issue(codec, SYSTEM_MODEL_CONFIG_ID, "shared")
    response = asyncio.run(
        proxy.run(token, ModelProxyRequest.model_validate(proxy_request()))
    )
    stored = asyncio.run(runs.get(codec.decode(token).model_run_id))

    assert response.model_name == "shared-story-model"
    assert stored is not None
    assert stored.model_config_id is None
    assert stored.total_tokens == 3

    asyncio.run(proxy.aclose())
    asyncio.run(configs.aclose())


def test_proxy_calls_selected_model_and_records_normalized_usage(proxy_api) -> None:
    client, codec, runs, provider_requests, model_config_id = proxy_api
    token = issue(codec, model_config_id, "success")

    response = client.post(
        "/api/v1/internal/model-proxy/chat-completions",
        json=proxy_request(),
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200, response.text
    assert response.json() == {
        "content": '{"answer":"完成"}',
        "model_name": "story-model",
        "provider_request_id": "chatcmpl-proxy-test",
        "finish_reason": "stop",
        "usage": {
            "prompt_tokens": 12,
            "completion_tokens": 5,
            "total_tokens": 17,
        },
    }

    assert len(provider_requests) == 1
    provider_body = json.loads(provider_requests[0].content)
    assert provider_requests[0].headers["Authorization"] == f"Bearer {API_KEY}"
    assert provider_body["model"] == "story-model"
    assert provider_body["response_format"] == {"type": "json_object"}

    model_run_id = codec.decode(token).model_run_id
    run = asyncio.run(runs.get(model_run_id))
    assert run is not None
    assert run.status == "succeeded"
    assert run.total_tokens == 17
    assert run.task == "write_draft"
    assert run.model_config_id == model_config_id
    assert token not in json.dumps(run.request_payload)
    assert API_KEY not in json.dumps(run.request_payload)

    # A Dify HTTP retry returns the stored normalized response without paying twice.
    replay = client.post(
        "/api/v1/internal/model-proxy/chat-completions",
        json=proxy_request(),
        headers={"Authorization": f"Bearer {token}"},
    )
    assert replay.status_code == 200
    assert replay.json() == response.json()
    assert len(provider_requests) == 1


def test_proxy_records_provider_and_output_failures(proxy_api) -> None:
    client, codec, runs, _, model_config_id = proxy_api
    for suffix, content, expected_code, saved_code in (
        ("limited", "rate limit", "MODEL_PROVIDER_ERROR", "provider_http_429"),
        (
            "balance",
            "insufficient balance",
            "MODEL_PROVIDER_ERROR",
            "provider_http_402",
        ),
        ("timeout", "timeout", "MODEL_PROVIDER_ERROR", "provider_timeout"),
        (
            "invalid",
            "bad json",
            "MODEL_PROVIDER_RESPONSE_INVALID",
            "provider_response_invalid",
        ),
    ):
        token = issue(codec, model_config_id, suffix)
        response = client.post(
            "/api/v1/internal/model-proxy/chat-completions",
            json=proxy_request(content),
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 502
        assert response.json()["error"]["code"] == expected_code
        run = asyncio.run(runs.get(codec.decode(token).model_run_id))
        assert run is not None
        assert run.status == "failed"
        assert run.error_code == saved_code
        assert run.duration_ms is not None


def test_proxy_retries_without_temperature_when_provider_rejects_it(proxy_api) -> None:
    client, codec, runs, provider_requests, model_config_id = proxy_api
    token = issue(codec, model_config_id, "temperature-fallback")

    response = client.post(
        "/api/v1/internal/model-proxy/chat-completions",
        json=proxy_request("temperature restricted"),
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200, response.text
    assert len(provider_requests) == 2
    first_body = json.loads(provider_requests[0].content)
    retry_body = json.loads(provider_requests[1].content)
    assert first_body["temperature"] == 0.2
    assert "temperature" not in retry_body
    run = asyncio.run(runs.get(codec.decode(token).model_run_id))
    assert run is not None
    assert run.status == "succeeded"


def test_proxy_rejects_missing_tampered_and_expired_tokens(proxy_api) -> None:
    client, codec, _, provider_requests, model_config_id = proxy_api
    missing = client.post(
        "/api/v1/internal/model-proxy/chat-completions", json=proxy_request()
    )
    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "MODEL_PROXY_TOKEN_INVALID"

    token = issue(codec, model_config_id, "tampered")
    tampered = client.post(
        "/api/v1/internal/model-proxy/chat-completions",
        json=proxy_request(),
        headers={"Authorization": f"Bearer {token[:-1]}x"},
    )
    assert tampered.status_code == 401
    assert tampered.json()["error"]["code"] == "MODEL_PROXY_TOKEN_INVALID"
    assert provider_requests == []

    now = [1000.0]
    expiring = ModelRunTokenCodec("another-signing-key-with-32-characters", clock=lambda: now[0])
    short_token = expiring.issue(
        user_id="u_proxy_test",
        conversation_id="c_proxy_test",
        workflow_run_id="wr_expired",
        task=WorkflowTask.ANALYZE_TURN,
        model_config_id=model_config_id,
    )
    now[0] = 2000
    with pytest.raises(DomainError) as error:
        expiring.decode(short_token)
    assert error.value.code.value == "MODEL_PROXY_TOKEN_INVALID"
