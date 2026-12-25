import json
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.agent.mock_gateway import MockAgentGateway
from app.main import create_app
from app.schemas import Draft, DraftVerification

ROOT_DIR = Path(__file__).resolve().parents[3]
DEMO_STORY = json.loads(
    (ROOT_DIR / "content" / "examples" / "retirement-dance.json").read_text(encoding="utf-8")
)


@pytest.fixture
def client() -> TestClient:
    with TestClient(create_app()) as test_client:
        yield test_client


def request_payload(version: int) -> dict[str, object]:
    return {"request_id": str(uuid4()), "expected_version": version}


def create_conversation(client: TestClient) -> dict[str, object]:
    response = client.post(
        "/api/v1/conversations",
        json={"request_id": str(uuid4())},
    )
    assert response.status_code == 201
    return response.json()


def test_mock_flow_reaches_complete_without_database_or_dify(client: TestClient) -> None:
    conversation = create_conversation(client)
    conversation_id = conversation["conversation_id"]

    assert conversation["ui_state"] == "question"
    assert conversation["question"]["slot"] == "event"

    answers = DEMO_STORY["answers"]
    answers_by_slot = {
        "event": answers[0],
        "scene": "这件事发生在退休后的社区活动室。",
        "action": answers[1],
        "result": answers[2],
        "feeling": answers[3],
    }
    submitted_answers: list[str] = []
    while conversation["question"] is not None:
        answer = answers_by_slot[conversation["question"]["slot"]]
        submitted_answers.append(answer)
        response = client.post(
            f"/api/v1/conversations/{conversation_id}/turns",
            json={
                "request_id": str(uuid4()),
                "expected_version": conversation["version"],
                "answer": answer,
            },
        )
        assert response.status_code == 200
        conversation = response.json()

    assert conversation["ui_state"] == "question"
    assert conversation["question"] is None
    assert "预计可整理成约" in conversation["message"]

    response = client.post(
        f"/api/v1/conversations/{conversation_id}/organize",
        json=request_payload(conversation["version"]),
    )
    assert response.status_code == 200
    conversation = response.json()
    assert conversation["ui_state"] == "review"
    assert conversation["question"] is None
    assert conversation["story_card"]["event"] == answers[0]

    response = client.post(
        f"/api/v1/conversations/{conversation_id}/story-card/confirm",
        json=request_payload(conversation["version"]),
    )
    assert response.status_code == 200
    conversation = response.json()
    assert conversation["ui_state"] == "draft"
    assert conversation["draft"] is None

    response = client.post(
        f"/api/v1/conversations/{conversation_id}/draft",
        json=request_payload(conversation["version"]),
    )
    assert response.status_code == 200
    conversation = response.json()
    assert conversation["draft"]["verification"]["status"] == "passed"
    assert all(answer in conversation["draft"]["content"] for answer in submitted_answers)

    response = client.post(
        f"/api/v1/conversations/{conversation_id}/complete",
        json=request_payload(conversation["version"]),
    )
    assert response.status_code == 200
    conversation = response.json()
    assert conversation["ui_state"] == "complete"
    assert conversation["actions"] == [
        {"type": "continue_editing", "label": "继续修改"},
        {"type": "restart", "label": "讲述新故事"},
    ]

    response = client.post(
        f"/api/v1/conversations/{conversation_id}/organize",
        json={**request_payload(conversation["version"]), "intent": "continue_editing"},
    )
    assert response.status_code == 200
    conversation = response.json()
    assert conversation["ui_state"] == "question"
    assert conversation["draft"] is None
    assert conversation["story_card"] is not None
    assert conversation["messages"][-2]["role"] == "draft"
    assert conversation["messages"][-1]["role"] == "guide"
    assert "怎样修改" in conversation["message"]


def test_organize_early_keeps_known_facts(client: TestClient) -> None:
    conversation = create_conversation(client)
    conversation_id = conversation["conversation_id"]
    answer = "去年我第一次独自坐高铁去看望老朋友。"

    response = client.post(
        f"/api/v1/conversations/{conversation_id}/turns",
        json={**request_payload(conversation["version"]), "answer": answer},
    )
    conversation = response.json()
    response = client.post(
        f"/api/v1/conversations/{conversation_id}/organize",
        json=request_payload(conversation["version"]),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["ui_state"] == "review"
    assert body["story_card"]["event"] == answer


def test_profile_messages_and_skip_are_available_to_the_frontend(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/v1/conversations",
        json={
            "request_id": str(uuid4()),
            "profile": {
                "ageRange": "60–69 岁",
                "gender": "女",
                "hobbies": ["跳舞"],
            },
        },
    )
    created = response.json()
    assert response.status_code == 201
    assert "跳舞" in created["question"]["text"]
    assert created["messages"] == [
        {"role": "guide", "text": created["question"]["text"]}
    ]
    assert "skip" in {action["type"] for action in created["actions"]}

    response = client.post(
        f"/api/v1/conversations/{created['conversation_id']}/skip",
        json=request_payload(created["version"]),
    )
    skipped = response.json()
    assert response.status_code == 200
    assert skipped["question"]["slot"] != "event"
    assert skipped["messages"][-2]["text"] == "这题先跳过。"


def test_story_card_can_be_edited_before_confirmation(client: TestClient) -> None:
    conversation = create_conversation(client)
    conversation_id = conversation["conversation_id"]
    response = client.post(
        f"/api/v1/conversations/{conversation_id}/organize",
        json=request_payload(conversation["version"]),
    )
    conversation = response.json()
    edited_card = {
        "title": "第一次远行",
        "event": "去年第一次独自坐高铁去看朋友。",
        "action": "自己买票并找到了座位。",
        "result": "顺利见到了老朋友。",
        "feeling": "既紧张又开心。",
    }

    response = client.patch(
        f"/api/v1/conversations/{conversation_id}/story-card",
        json={
            **request_payload(conversation["version"]),
            "story_card": edited_card,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["version"] == conversation["version"] + 1
    assert body["story_card"] == edited_card


def test_draft_is_rejected_before_story_card_confirmation(client: TestClient) -> None:
    conversation = create_conversation(client)
    conversation_id = conversation["conversation_id"]

    response = client.post(
        f"/api/v1/conversations/{conversation_id}/draft",
        json=request_payload(conversation["version"]),
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "ACTION_NOT_ALLOWED"


def test_repeated_request_id_is_idempotent(client: TestClient) -> None:
    conversation = create_conversation(client)
    conversation_id = conversation["conversation_id"]
    payload = {
        "request_id": str(uuid4()),
        "expected_version": conversation["version"],
        "answer": "我第一次参加社区活动。",
    }

    first = client.post(f"/api/v1/conversations/{conversation_id}/turns", json=payload)
    second = client.post(f"/api/v1/conversations/{conversation_id}/turns", json=payload)
    current = client.get(f"/api/v1/conversations/{conversation_id}")

    assert first.status_code == second.status_code == current.status_code == 200
    assert first.json() == second.json() == current.json()
    assert current.json()["version"] == 2


def test_stale_version_uses_unified_error(client: TestClient) -> None:
    conversation = create_conversation(client)
    conversation_id = conversation["conversation_id"]
    response = client.post(
        f"/api/v1/conversations/{conversation_id}/organize",
        json=request_payload(conversation["version"] + 1),
    )

    assert response.status_code == 409
    body = response.json()["error"]
    assert body["code"] == "VERSION_CONFLICT"
    assert body["details"] == {"expected_version": 2, "current_version": 1}


def test_missing_answer_uses_unified_error(client: TestClient) -> None:
    conversation = create_conversation(client)
    response = client.post(
        f"/api/v1/conversations/{conversation['conversation_id']}/turns",
        json=request_payload(conversation["version"]),
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INPUT_MISSING"


def test_unknown_conversation_uses_unified_error(client: TestClient) -> None:
    response = client.get("/api/v1/conversations/c_missing")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "CONVERSATION_NOT_FOUND"


def test_review_changes_are_versioned(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    async def write(self, *args, **kwargs):
        return Draft.model_validate({
            "content": "第一次跳舞，我有点紧张。",
            "verification": {
                "status": "needs_confirmation",
                "issues": [],
                "ai_additions": [{"text": "我有点紧张", "type": "emotion"}],
            },
        })

    async def verify(self, card, content, **kwargs):
        assert card.event and kwargs["context"]["conversation_history_json"]
        status = "needs_revision" if "冠军" in content else "passed"
        return Draft(content=content, verification=DraftVerification.model_validate({"status": status}))

    monkeypatch.setattr(MockAgentGateway, "write_draft", write)
    monkeypatch.setattr(MockAgentGateway, "verify_draft", verify)
    state = create_conversation(client)
    path = "/api/v1/conversations/" + state["conversation_id"]

    def post(route, code=200, **extra):
        nonlocal state
        res = client.post(path + route, json={**request_payload(state["version"]), **extra})
        assert res.status_code == code, res.text
        if code == 200:
            state = res.json()

    post("/turns", answer="第一次参加社区舞蹈队")
    if state["ui_state"] == "question":
        post("/organize")
    post("/story-card/confirm")
    post("/draft")
    assert "finish" not in [a["type"] for a in state["actions"]]
    post("/complete", 409)
    post("/draft/review", 422, intent="confirm", content="替换")
    old = state["version"]
    post("/draft/review", intent="confirm")
    assert state["draft"]["confirmed_at"]
    assert state["draft"]["verification"]["status"] == "needs_confirmation"
    assert "finish" in [a["type"] for a in state["actions"]]
    post("/draft/review", 409, intent="confirm", expected_version=old)
    post("/draft")
    assert not state["draft"]["confirmed_at"]
    post("/draft/review", intent="confirm")
    post("/draft/review", intent="recheck", content="得了冠军")
    assert not state["draft"]["confirmed_at"]
    post("/complete", 409)
    post("/draft/review", intent="confirm")
    assert state["draft"]["verification"]["status"] == "needs_revision"
    assert state["draft"]["confirmed_at"]
    assert "finish" in [a["type"] for a in state["actions"]]
    post("/draft/review", intent="recheck", content="第一次参加社区舞蹈队。")
    post("/complete")
    assert state["draft"]["content"] == "第一次参加社区舞蹈队。"

def test_preferences_follow_each_request(client: TestClient, monkeypatch) -> None:
    state = create_conversation(client)
    path = "/api/v1/conversations/" + state["conversation_id"]
    agent = client.app.state.conversation_service._agent
    prefs = {"address": "阿姨", "style": "朴实真诚", "length": "100 字以内", "polish": False}
    seen = []

    def spy(fn):
        async def record(*args, **kwargs):
            seen.append(json.loads(kwargs["context"]["user_preferences_json"]))
            return await fn(*args, **kwargs)
        return record

    for name in ("analyze_turn", "write_draft"):
        monkeypatch.setattr(agent, name, spy(getattr(agent, name)))

    for route in ["turns", "organize", "story-card/confirm", "draft", "draft"]:
        body = request_payload(state["version"])
        if route == "turns":
            body["answer"] = DEMO_STORY["answers"][0]
        if route != "story-card/confirm":
            body["user_preferences"] = prefs
        response = client.post(f"{path}/{route}", json=body)
        assert response.status_code == 200, response.text
        state = response.json()
        if route == "draft":
            assert seen[-1] == prefs
            prefs = dict(prefs, length="200 字以上", polish=True)
    assert seen[0]["polish"] is False
    assert seen[-1]["polish"] is True
