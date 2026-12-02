from __future__ import annotations

import json
import logging
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.request_logging import REQUEST_LOGGER_NAME
from app.main import create_app


def _request_logs(caplog) -> list[dict[str, object]]:
    return [
        json.loads(record.message)
        for record in caplog.records
        if record.name == REQUEST_LOGGER_NAME
    ]


def test_success_log_is_correlated_and_does_not_contain_story_text(caplog) -> None:
    secret_story = "PRIVATE_STORY_TEXT_7f841b 我在海边遇到了老朋友"
    caplog.set_level(logging.INFO, logger=REQUEST_LOGGER_NAME)

    with TestClient(create_app()) as client:
        created = client.post(
            "/api/v1/conversations",
            json={"request_id": str(uuid4())},
        ).json()
        creation_log = _request_logs(caplog)[0]
        assert creation_log["conversation_id"] == created["conversation_id"]
        caplog.clear()
        response = client.post(
            f"/api/v1/conversations/{created['conversation_id']}/turns",
            headers={"X-Request-ID": "frontend-request-123"},
            json={
                "request_id": str(uuid4()),
                "expected_version": created["version"],
                "answer": secret_story,
            },
        )

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "frontend-request-123"
    logs = _request_logs(caplog)
    assert len(logs) == 1
    assert logs[0] == {
        "event": "http_request_completed",
        "request_id": "frontend-request-123",
        "conversation_id": created["conversation_id"],
        "method": "POST",
        "path": "/api/v1/conversations/{conversation_id}/turns",
        "status_code": 200,
        "elapsed_ms": logs[0]["elapsed_ms"],
        "error_type": None,
    }
    assert isinstance(logs[0]["elapsed_ms"], float)
    assert logs[0]["elapsed_ms"] >= 0
    assert secret_story not in caplog.text


def test_error_log_and_response_share_request_id_and_error_type(caplog) -> None:
    caplog.set_level(logging.INFO, logger=REQUEST_LOGGER_NAME)

    with TestClient(create_app()) as client:
        created = client.post(
            "/api/v1/conversations",
            json={"request_id": str(uuid4())},
        ).json()
        caplog.clear()
        response = client.post(
            f"/api/v1/conversations/{created['conversation_id']}/organize",
            headers={"X-Request-ID": "frontend-error-456"},
            json={
                "request_id": str(uuid4()),
                "expected_version": created["version"] + 1,
            },
        )

    assert response.status_code == 409
    assert response.headers["X-Request-ID"] == "frontend-error-456"
    assert response.json()["error"]["request_id"] == "frontend-error-456"
    log = _request_logs(caplog)[0]
    assert log["conversation_id"] == created["conversation_id"]
    assert log["status_code"] == 409
    assert log["error_type"] == "VERSION_CONFLICT"


def test_unsafe_request_id_is_replaced() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/health", headers={"X-Request-ID": "x" * 101})

    request_id = response.headers["X-Request-ID"]
    assert request_id.startswith("req_")
    assert len(request_id) <= 100


def test_frontend_origin_can_call_api_and_read_request_id() -> None:
    with TestClient(create_app()) as client:
        preflight = client.options(
            "/api/v1/conversations",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type,x-request-id",
            },
        )
        response = client.post(
            "/api/v1/conversations",
            headers={
                "Origin": "http://localhost:3000",
                "X-Request-ID": "frontend-cors-789",
            },
            json={"request_id": str(uuid4())},
        )

    assert preflight.status_code == 200
    assert preflight.headers["Access-Control-Allow-Origin"] == "http://localhost:3000"
    assert response.status_code == 201
    assert response.headers["Access-Control-Allow-Origin"] == "http://localhost:3000"
    assert "X-Request-ID" in response.headers["Access-Control-Expose-Headers"]
