from __future__ import annotations

import json

import httpx
import pytest

from app.agent.contracts import AGENT_WORKFLOW_VERSION, AnalyzeTurnData, WorkflowTask
from app.agent.dify_client import DifyClient
from app.agent.dify_gateway import DifyAgentGateway
from app.agent.errors import DifyOutputError
from app.agent.run_recorder import InMemoryWorkflowRunRecorder, WorkflowRunStatus
from app.schemas import QuestionSlot, StoryCard, UserProfile


def envelope(task: WorkflowTask, data: dict[str, object]) -> dict[str, object]:
    return {
        "schema_version": AGENT_WORKFLOW_VERSION,
        "ok": True,
        "task": task.value,
        "data": data,
        "error": None,
    }


def dify_response(result: dict[str, object]) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "task_id": "task-1",
            "workflow_run_id": "run-1",
            "data": {
                "id": "run-1",
                "status": "succeeded",
                "outputs": {"result": json.dumps(result, ensure_ascii=False)},
            },
        },
    )


def make_client(
    http_client: httpx.AsyncClient, *, max_retries: int = 0
) -> DifyClient:
    return DifyClient(
        base_url="https://dify.test/v1",
        api_keys={task: f"key-{task.value}" for task in WorkflowTask},
        timeout_seconds=1,
        max_retries=max_retries,
        retry_backoff_seconds=0,
        http_client=http_client,
    )


@pytest.mark.asyncio
async def test_gateway_validates_structured_output_and_records_success() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer key-analyze_turn"
        body = json.loads(request.content)
        assert body["response_mode"] == "blocking"
        assert body["user"] == "c_test"
        assert body["inputs"]["schema_version"] == AGENT_WORKFLOW_VERSION
        assert json.loads(body["inputs"]["answer_slots_json"]) == ["event"]
        return dify_response(
            envelope(
                WorkflowTask.ANALYZE_TURN,
                {
                    "facts": {
                        "title": "社区舞蹈课",
                        "event": "我第一次参加社区舞蹈课。",
                        "action": None,
                        "result": None,
                        "feeling": None,
                    },
                    "missing_slots": ["action", "result", "feeling"],
                    "safety_flag": "safe",
                },
            )
        )

    recorder = InMemoryWorkflowRunRecorder()
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://dify.test/v1/"
    ) as http_client:
        gateway = DifyAgentGateway(make_client(http_client), recorder)
        story_card = await gateway.organize_story(
            ["我第一次参加社区舞蹈课。"], conversation_id="c_test"
        )

    assert story_card.title == "社区舞蹈课"
    run = next(iter(recorder.runs.values()))
    assert run.status is WorkflowRunStatus.SUCCEEDED
    assert run.task is WorkflowTask.ANALYZE_TURN
    assert "我第一次" not in run.input_summary


@pytest.mark.asyncio
async def test_missing_output_field_is_rejected_and_recorded() -> None:
    async def handler(_: httpx.Request) -> httpx.Response:
        return dify_response(
            envelope(
                WorkflowTask.ANALYZE_TURN,
                {
                    "facts": {
                        "title": "故事",
                        "event": "一段经历。",
                        "action": None,
                        "result": None,
                        "feeling": None,
                    },
                    "missing_slots": [],
                },
            )
        )

    recorder = InMemoryWorkflowRunRecorder()
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://dify.test/v1/"
    ) as http_client:
        gateway = DifyAgentGateway(make_client(http_client), recorder)
        with pytest.raises(DifyOutputError, match="schema validation"):
            await gateway.organize_story(["一段经历。"], conversation_id="c_test")

    run = next(iter(recorder.runs.values()))
    assert run.status is WorkflowRunStatus.FAILED
    assert run.error_code == "output_invalid"


@pytest.mark.asyncio
async def test_timeout_is_retried_once() -> None:
    calls = 0

    async def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise httpx.ReadTimeout("slow workflow")
        return dify_response(
            envelope(
                WorkflowTask.COMPOSE_QUESTION,
                {"question": {"slot": "event", "text": "请讲一段您想记录的经历。"}},
            )
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://dify.test/v1/"
    ) as http_client:
        client = make_client(http_client, max_retries=1)
        output = await client.run(
            task=WorkflowTask.COMPOSE_QUESTION,
            inputs={"schema_version": AGENT_WORKFLOW_VERSION},
            user="c_test",
        )

    assert calls == 2
    assert output["task"] == "compose_question"


@pytest.mark.asyncio
async def test_follow_up_receives_analyzed_missing_slots() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        inputs = body["inputs"]
        assert json.loads(inputs["answer_slots_json"]) == ["event"]
        assert json.loads(inputs["missing_slots_json"]) == ["action", "feeling"]
        assert json.loads(inputs["facts_json"])["event"] == "我参加了社区活动。"
        assert json.loads(inputs["profile_json"])["hobbies"] == ["跳舞"]
        return dify_response(
            envelope(
                WorkflowTask.COMPOSE_QUESTION,
                {"question": {"slot": "action", "text": "您当时具体做了什么？"}},
            )
        )

    analysis = AnalyzeTurnData(
        facts=StoryCard(title="社区活动", event="我参加了社区活动。"),
        missing_slots=[QuestionSlot.ACTION, QuestionSlot.FEELING],
        safety_flag="safe",
    )
    recorder = InMemoryWorkflowRunRecorder()
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://dify.test/v1/"
    ) as http_client:
        gateway = DifyAgentGateway(make_client(http_client), recorder)
        question = await gateway.follow_up_question(
            0,
            answers=["我参加了社区活动。"],
            answer_slots=["event"],
            analysis=analysis,
            conversation_id="c_test",
            profile=UserProfile(ageRange="60–69 岁", gender="女", hobbies=["跳舞"]),
        )

    assert question.slot is QuestionSlot.ACTION


@pytest.mark.asyncio
async def test_draft_is_written_then_verified_by_separate_workflows() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        authorization = request.headers["authorization"]
        if authorization == "Bearer key-write_draft":
            return dify_response(
                envelope(
                    WorkflowTask.WRITE_DRAFT,
                    {"content": "我第一次参加社区舞蹈课。"},
                )
            )
        assert authorization == "Bearer key-verify_draft"
        return dify_response(
            envelope(
                WorkflowTask.VERIFY_DRAFT,
                {"status": "passed", "issues": []},
            )
        )

    recorder = InMemoryWorkflowRunRecorder()
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://dify.test/v1/"
    ) as http_client:
        gateway = DifyAgentGateway(make_client(http_client), recorder)
        draft = await gateway.write_draft(
            StoryCard(
                title="社区舞蹈课",
                event="我第一次参加社区舞蹈课。",
            ),
            conversation_id="c_test",
        )

    assert draft.verification.status == "passed"
    assert {run.task for run in recorder.runs.values()} == {
        WorkflowTask.WRITE_DRAFT,
        WorkflowTask.VERIFY_DRAFT,
    }


@pytest.mark.asyncio
async def test_natural_language_only_output_is_rejected() -> None:
    async def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": {
                    "status": "succeeded",
                    "outputs": {"result": "这是一段没有 JSON 结构的自然语言。"},
                }
            },
        )

    recorder = InMemoryWorkflowRunRecorder()
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://dify.test/v1/"
    ) as http_client:
        gateway = DifyAgentGateway(make_client(http_client), recorder)
        with pytest.raises(DifyOutputError, match="JSON object"):
            await gateway.organize_story(["一段经历。"], conversation_id="c_test")

    run = next(iter(recorder.runs.values()))
    assert run.status is WorkflowRunStatus.FAILED
    assert run.error_code == "output_not_json"
