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
from app.services.model_proxy import ModelRunTokenCodec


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
async def test_gateway_accepts_success_without_nullable_error_field() -> None:
    async def handler(_: httpx.Request) -> httpx.Response:
        result = envelope(
            WorkflowTask.ANALYZE_TURN,
            {
                "facts": {
                    "title": "今天晒太阳",
                    "time": "今天",
                    "event": "晒太阳",
                },
                "missing_slots": ["place"],
                "safety_flag": "safe",
                "ready_to_generate": False,
                "reply": "晒太阳这件事，听着就挺舒服的。",
            },
        )
        result.pop("error")
        return dify_response(result)

    recorder = InMemoryWorkflowRunRecorder()
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://dify.test/v1/"
    ) as http_client:
        gateway = DifyAgentGateway(make_client(http_client), recorder)
        result = await gateway.analyze_turn(
            ["今天我去晒太阳"],
            answer_slots=["event"],
            conversation_id="c_test",
        )

    assert result.facts.title == "今天晒太阳"
    run = next(iter(recorder.runs.values()))
    assert run.status is WorkflowRunStatus.SUCCEEDED


@pytest.mark.asyncio
@pytest.mark.parametrize("empty_title", [None, "", "   "])
async def test_gateway_fills_missing_story_title_from_event(empty_title: object) -> None:
    async def handler(_: httpx.Request) -> httpx.Response:
        return dify_response(
            envelope(
                WorkflowTask.ANALYZE_TURN,
                {
                    "facts": {
                        "title": empty_title,
                        "event": "我和老伴儿一起晒太阳。",
                        "action": None,
                        "result": None,
                        "feeling": None,
                    },
                    "missing_slots": ["scene", "action", "result", "feeling"],
                    "safety_flag": "safe",
                    "estimated_draft_chars": 120,
                    "ready_to_generate": False,
                    "reply": "那次晒太阳是在什么时候、什么地方呢？",
                },
            )
        )

    recorder = InMemoryWorkflowRunRecorder()
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://dify.test/v1/"
    ) as http_client:
        gateway = DifyAgentGateway(make_client(http_client), recorder)
        result = await gateway.analyze_turn(
            ["我和老伴儿一起晒太阳。"],
            answer_slots=["event"],
            conversation_id="c_test",
        )

    assert result.facts.title == "我和老伴儿一起晒太阳"
    run = next(iter(recorder.runs.values()))
    assert run.status is WorkflowRunStatus.SUCCEEDED


@pytest.mark.asyncio
async def test_gateway_replaces_internal_model_snapshot_with_signed_run_token() -> None:
    codec = ModelRunTokenCodec("gateway-signing-key-with-more-than-32-bytes")

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        inputs = body["inputs"]
        assert "__model_user_id" not in inputs
        assert "__model_config_id" not in inputs
        claims = codec.decode(inputs["model_proxy_token"])
        assert claims.user_id == "u_owner"
        assert claims.conversation_id == "c_snapshot"
        assert claims.model_config_id == "mc_selected"
        assert claims.task is WorkflowTask.ANALYZE_TURN
        return dify_response(
            envelope(
                WorkflowTask.ANALYZE_TURN,
                {
                    "facts": {"title": "故事", "event": "一段经历。"},
                    "missing_slots": [],
                    "safety_flag": "safe",
                },
            )
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://dify.test/v1/"
    ) as http_client:
        gateway = DifyAgentGateway(
            make_client(http_client),
            InMemoryWorkflowRunRecorder(),
            model_run_token_issuer=codec,
        )
        result = await gateway.analyze_turn(
            ["一段经历。"],
            answer_slots=["event"],
            conversation_id="c_snapshot",
            context={
                "__model_user_id": "u_owner",
                "__model_config_id": "mc_selected",
            },
        )

    assert result.facts.title == "故事"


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
        assert inputs["follow_up_index"] == "0"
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
@pytest.mark.parametrize("with_preferences", [False, True])
async def test_unified_workflow_round_trip(with_preferences: bool) -> None:
    prefs = {"address": "阿姨", "style": "轻松幽默", "length": "100 字以内", "polish": False}
    context = {"user_preferences_json": json.dumps(prefs)} if with_preferences else {}
    event = "我参加了社区舞蹈课。"
    card = StoryCard(title="舞蹈课", event=event, time="退休后", place="社区", people="邻居")
    calls = []

    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/workflows/run"
        assert request.headers["authorization"] == "Bearer shared"
        inputs = json.loads(request.content)["inputs"]
        assert set(inputs) == {"task", "payload_json", "schema_version"}
        assert inputs["schema_version"] == "1.0.0"
        task = WorkflowTask(inputs["task"])
        calls.append(task)
        payload = json.loads(inputs["payload_json"])
        if with_preferences and task != WorkflowTask.VERIFY_DRAFT:
            assert payload["user_preferences"] == prefs
        else:
            assert "user_preferences" not in payload
        if task in (WorkflowTask.ANALYZE_TURN, WorkflowTask.COMPOSE_QUESTION):
            assert payload["answers"] == [event]
        else:
            assert payload["story_card"] == card.model_dump()
        if task == WorkflowTask.ANALYZE_TURN:
            data = {"facts": card.model_dump(), "missing_slots": ["action"], "safety_flag": "safe"}
        elif task == WorkflowTask.COMPOSE_QUESTION:
            assert payload["follow_up_index"] == "0"
            assert payload["missing_slots"] == ["action"]
            data = {"question": {"slot": "action", "text": "您做了什么？"}}
        elif task == WorkflowTask.WRITE_DRAFT:
            if with_preferences:
                assert payload["style"].startswith("轻松幽默，100 字以内")
            else:
                assert payload["style"] == "warm_natural_story_500_to_800_chars"
            data = {"content": event}
        else:
            assert payload["draft"] == event
            data = {"status": "needs_revision", "issues": ["测试核查结果"]}
        return dify_response(envelope(task, data))

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://dify.test/v1/"
    ) as http_client:
        client = DifyClient(
            base_url="https://dify.test/v1",
            api_keys=dict.fromkeys(WorkflowTask, "shared"),
            unified_tasks=frozenset(WorkflowTask),
            timeout_seconds=1,
            max_retries=0,
            retry_backoff_seconds=0,
            http_client=http_client,
        )
        gateway = DifyAgentGateway(client, InMemoryWorkflowRunRecorder())
        analysis = await gateway.analyze_turn([event], answer_slots=["event"], conversation_id="c", context=context)
        await gateway.follow_up_question(
            0, answers=[event], answer_slots=["event"], analysis=analysis, conversation_id="c", context=context
        )
        draft = await gateway.write_draft(analysis.facts, conversation_id="c", context=context)
    assert draft.verification.status == "needs_revision"
    assert calls == list(WorkflowTask)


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


@pytest.mark.asyncio
@pytest.mark.parametrize("separate", [False, True])
async def test_continuous_unified_chat_and_revision(caplog, separate) -> None:
    caplog.set_level("INFO", logger="uvicorn.error.storyglow.dify")
    from uuid import uuid4

    from app.services.conversation import ConversationService
    from app.services.repositories import InMemoryConversationRepository

    calls = []

    async def handler(request: httpx.Request) -> httpx.Response:
        inputs = json.loads(request.content)["inputs"]
        task = WorkflowTask(inputs["task"])
        payload = json.loads(inputs["payload_json"])
        calls.append((task, payload))
        history = payload["conversation_history"]
        assert 1 <= len(history) <= 4
        if task == WorkflowTask.COMPOSE_QUESTION:
            assert separate
            question = (
                "当时谁陪着您？"
                if payload["intent"] == "continue_chat"
                else "还记得什么？"
            )
            return dify_response(
                envelope(task, {"question": {"slot": "scene", "text": question}})
            )
        if task == WorkflowTask.ANALYZE_TURN:
            if payload.get("current_story_card") is not None:
                assert len(payload["answers"]) <= 2
            if payload["intent"] == "continue_chat":
                assert history[-1]["role"] == "assistant"
                return dify_response(envelope(task, {
                    "facts": payload["current_story_card"],
                    "ready_to_generate": False, "estimated_draft_chars": 300,
                    "reply": "当时谁陪着您？", "safety_flag": "safe",
                }))
            if payload["intent"] == "organize":
                event = payload["answers"][-1]
            else:
                assert history[-1]["role"] == "user"
                event = history[-1]["content"]
                if event == "让我想想":
                    return dify_response(envelope(task, {
                        "facts": {"title": "故乡", "event": "故乡"},
                        "missing_slots": [], "ready_to_generate": False,
                        "reply": "好，您慢慢想。", "safety_flag": "safe",
                    }))
            analyze_calls = sum(1 for called_task, _ in calls if called_task is task)
            ready = analyze_calls >= 5
            data = {
                "facts": {"title": "故乡", "event": event},
                "ready_to_generate": ready,
                "estimated_draft_chars": 620 if ready else 300,
                "reply": "已经整理好了。" if ready else "还记得什么？",
                "safety_flag": "safe",
            }
        elif task == WorkflowTask.WRITE_DRAFT:
            data = {"content": payload["story_card"]["event"]}
        else:
            assert task == WorkflowTask.VERIFY_DRAFT
            assert history == calls[-2][1]["conversation_history"]
            data = {"status": "passed", "issues": []}
        return dify_response(envelope(task, data))

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://dify.test/v1/"
    ) as http_client:
        client = DifyClient(
            base_url="https://dify.test/v1",
            api_keys=dict.fromkeys(WorkflowTask, "shared"),
            unified_tasks=frozenset(WorkflowTask),
            timeout_seconds=1, max_retries=0, retry_backoff_seconds=0, http_client=http_client,
        )
        service = ConversationService(InMemoryConversationRepository(),
            DifyAgentGateway(client, InMemoryWorkflowRunRecorder()), separate_questions=separate)
        state = await service.create(uuid4())

        async def change(method, **kwargs):
            nonlocal state
            state = await method(state.conversation_id, request_id=uuid4(), expected_version=state.version, **kwargs)

        if separate:
            await change(service.submit_turn, answer="让我想想")
            assert state.question.text == "好，您慢慢想。"
            assert len(calls) == 1
        for i in range(3 if separate else 4):
            await change(service.submit_turn, answer=f"片段{i}")
            assert state.ui_state == "question"
            assert state.question.text.splitlines()[0] == "还记得什么？"
        await change(service.submit_turn, answer="南京")
        assert state.ui_state == "question"
        if separate:
            assert state.question.text == "还记得什么？"
        else:
            assert state.question is None
            assert "预计可整理成约620字" in state.message
        await change(service.organize)
        assert state.ui_state == "review"
        await change(service.organize, intent="continue_chat")
        assert state.ui_state == "question"
        expected_question = "当时谁陪着您？"
        assert state.question.text == expected_question
        assert state.story_card.event == "南京"
        await change(service.submit_turn, answer="苏州")
        assert calls[-1][1]["current_story_card"]["event"] == "南京"
        assert state.ui_state == "question"
        assert state.story_card.event == "苏州"
        await change(service.organize)
        await change(service.confirm_story_card)
        await change(service.generate_draft)
        assert state.draft.content == "苏州"
        await change(service.submit_turn, answer="杭州")
        assert state.draft is None
        assert calls[-1][1]["conversation_history"][-2] == {"role": "draft", "content": "苏州"}
        assert state.ui_state == "question"
        assert state.story_card.event == "杭州"
        await change(service.organize)
        await change(service.confirm_story_card)
        await change(service.generate_draft)
        assert state.draft.content == "杭州"
        await change(service.complete)
        logs = "\n".join(caplog.messages)
        # Draft length is a writing target, not a backend retry or publishing gate.
        assert logs.count("stage=draft") == 2
        count = len(calls)
        assert f"stage=saved calls={count} attempts={count} failures=0" in logs
        assert f"reported_tokens=0 unknown_attempts={count}" in logs
        assert "intent=continue_chat" in logs and "verification=passed" in logs
        assert "杭州" not in logs and "tokens=unknown" in logs


@pytest.mark.asyncio
async def test_usage_after_retry_and_invalid_output(caplog):
    caplog.set_level("INFO", logger="uvicorn.error.storyglow.dify")
    attempts = 0

    async def handler(request):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise httpx.ReadTimeout("private-error")
        result = envelope(WorkflowTask.ANALYZE_TURN, {
            "facts": {"title": "private-title", "event": "private-story"},
            "ready_to_generate": True, "safety_flag": "safe",
        })
        return httpx.Response(200, json={
            "workflow_run_id": "run-123",
            "data": {"workflow_id": "wf-123", "total_tokens": 123, "elapsed_time": 0.3,
                     "status": "succeeded", "outputs": {"result": result if attempts == 2 else "private-invalid"}},
        })

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://dify.test/v1/"
    ) as http_client:
        gateway = DifyAgentGateway(make_client(http_client, max_retries=1), InMemoryWorkflowRunRecorder())
        async def analyze(story):
            await gateway.analyze_turn(
                ["private-input"], answer_slots=["event"], conversation_id=story
            )

        await analyze("a")
        with pytest.raises(DifyOutputError):
            await analyze("b")
        gateway.story_completed("a")
        gateway.story_completed("b")
    logs = "\n".join(caplog.messages)
    assert "private-" not in logs and "key-analyze_turn" not in logs
    assert "workflow_id=wf-123 workflow_run_id=run-123" in logs
    assert "ready_to_generate=true" in logs
    assert "story=a stage=saved calls=1 attempts=2 failures=0 reported_tokens=123 unknown_attempts=1" in logs
    assert "story=b stage=saved calls=1 attempts=1 failures=1 reported_tokens=123 unknown_attempts=0" in logs


@pytest.mark.asyncio
@pytest.mark.parametrize("routing", ["disabled", "unused", "enabled"])
async def test_unified_model_routing(routing):
    codec = ModelRunTokenCodec("gateway-signing-key-with-more-than-32-bytes")
    seen = []

    async def handler(request):
        inputs = json.loads(request.content)["inputs"]
        assert "model_proxy_token" not in inputs["payload_json"]
        assert "__model_" not in inputs["payload_json"]
        task = WorkflowTask(inputs["task"])
        tokens = [codec.decode(v) for k, v in inputs.items() if k.startswith("model_proxy_token")]
        expected = {""}
        if task == WorkflowTask.WRITE_DRAFT:
            expected.update({"firstreview", "revisionwriter", "secondreview"})
        assert {t.stage for t in tokens} == expected
        assert len({t.model_run_id for t in tokens}) == len(expected)
        assert all(t.task == task and t.model_config_id == "mc_selected" for t in tokens)
        seen.append(task)
        data = {"content": "学骑车。"} if task == WorkflowTask.WRITE_DRAFT else {
            "status": "passed", "issues": []
        }
        return dify_response(envelope(task, data))

    async def succeeded(token):
        assert codec.decode(token).task == seen[-1]
        return routing == "enabled"

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://dify.test/v1/"
    ) as http_client:
        client = DifyClient(
            base_url="https://dify.test/v1", api_keys=dict.fromkeys(WorkflowTask, "shared"),
            unified_tasks=frozenset(WorkflowTask), timeout_seconds=1, max_retries=0,
            retry_backoff_seconds=0, http_client=http_client,
        )
        gateway = DifyAgentGateway(
            client, InMemoryWorkflowRunRecorder(), proxy_succeeded=succeeded,
            model_run_token_issuer=None if routing == "disabled" else codec,
        )
        call = gateway.write_draft(
            StoryCard(title="骑车", event="学骑车。"), conversation_id="c_test",
            context={"__model_user_id": "u_owner", "__model_config_id": "mc_selected"},
        )
        if routing == "enabled":
            assert (await call).verification.status == "passed"
            assert seen == [WorkflowTask.WRITE_DRAFT, WorkflowTask.VERIFY_DRAFT]
        else:
            with pytest.raises(DifyOutputError):
                await call
            assert seen == ([] if routing == "disabled" else [WorkflowTask.WRITE_DRAFT])


@pytest.mark.asyncio
async def test_v34_question_acknowledgement_and_optional_card() -> None:
    from uuid import uuid4

    from app.schemas.conversation import StoryPreferences
    from app.services.conversation import ConversationService
    from app.services.repositories import InMemoryConversationRepository

    prefs = StoryPreferences(address="阿姨", style="朴实真诚", length="150 字左右", polish=False)
    histories = []
    indexes = []
    mode = "ask"
    ready = False

    async def handler(request: httpx.Request) -> httpx.Response:
        inputs = json.loads(request.content)["inputs"]
        payload = json.loads(inputs["payload_json"])
        assert payload["user_preferences"] == prefs.model_dump(exclude_none=True)
        task = WorkflowTask(inputs["task"])
        if task == WorkflowTask.ANALYZE_TURN:
            data = {
                "interview_version": "3.4", "next_action": mode, "ready_to_generate": ready,
                "facts": {"event": "练太极", "place": "公园", "title": "太极"},
                "material_assessment": {
                    "time": "missing", "place": "sufficient", "people": "not_applicable",
                    "event": "sufficient", "action": "partial", "result": "missing",
                    "feeling": "missing",
                },
                "assessment_reason": "有主题和地点。",
                "missing_slots": ["scene"] if mode == "ask" else [],
                "reply": "慢慢说，我在听。", "safety_flag": "safe",
            }
        else:
            assert task == WorkflowTask.COMPOSE_QUESTION
            assert payload["missing_slots"] == (["scene"] if mode == "ask" else [])
            assert payload["material_assessment"]["place"] == "sufficient"
            assert payload["ready_to_generate"] is ready
            assert payload["facts"]["place"] == "公园"
            indexes.append(int(payload["follow_up_index"]))
            histories.append(payload["conversation_history"])
            if len(indexes) == 2:
                data = {"question": {"slot": None, "text": "好，这段先放一放。"}}
            else:
                data = {"question": {"slot": "action", "text": f"阿姨，第{len(indexes)}次怎么练的？"}}
        result = envelope(task, data)
        if task == WorkflowTask.COMPOSE_QUESTION:
            result.pop("error")
            if len(indexes) == 1:
                raw = dify_response(result).json()
                raw["data"]["status"] = "partial-succeeded"
                return httpx.Response(200, json=raw)
        return dify_response(result)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://dify.test/v1/"
    ) as http_client:
        client = DifyClient(
            base_url="https://dify.test/v1", api_keys=dict.fromkeys(WorkflowTask, "shared"),
            unified_tasks=frozenset(WorkflowTask), timeout_seconds=1, max_retries=0,
            retry_backoff_seconds=0, http_client=http_client,
        )
        service = ConversationService(
            InMemoryConversationRepository(),
            DifyAgentGateway(client, InMemoryWorkflowRunRecorder()), separate_questions=True,
        )
        state = await service.create(uuid4())

        async def change(method, **kwargs):
            nonlocal state
            state = await method(
                state.conversation_id, request_id=uuid4(), expected_version=state.version,
                preferences=prefs, **kwargs,
            )

        await change(service.submit_turn, answer="我在公园练太极。")
        assert state.question.slot == "action" and state.messages[-1].card_ready is False
        await change(service.submit_turn, answer="记不清了。")
        assert state.question is None and state.message == "好，这段先放一放。"
        assert not state.messages[-1].card_ready and state.ui_state == "question"
        assert all(action.type != "skip" for action in state.actions)
        ready = True
        await change(service.submit_turn, answer="后来我带新人练。")
        assert state.ui_state == "review" and state.messages[-1].card_ready
        mode = "ask"
        await change(service.organize, intent="continue_chat")
        assert state.question is not None
        for i in range(10):
            await change(service.submit_turn, answer=f"片段{i}")
            assert state.messages[-1].card_ready and state.question.slot == "action"
        assert indexes == [0, 1, *range(1, 12)]
        assert histories[-1][1]["content"] == "我在公园练太极。"
        await change(service.organize)
        assert state.ui_state == "review"
        mode = "respond"
        await change(service.organize, intent="continue_chat")
        assert state.ui_state == "question" and state.question is not None
        assert state.messages[-1].card_ready is False
        for mode in ("clarify", "safety"):
            await change(service.organize)
            assert state.ui_state == "question" and not state.messages[-1].card_ready
        mode = "review"
        ready = False
        await change(service.submit_turn, answer="先帮我整理这些。")
        assert state.ui_state == "review" and len(indexes) == 14


def test_v34_history_budget_preserves_latest_exchange():
    messages = [{"role": "user", "content": str(i) * 1500} for i in range(22)]
    inputs = DifyClient._unified_inputs(WorkflowTask.ANALYZE_TURN, {
        "schema_version": "1.0.0", "conversation_history_json": json.dumps(messages),
        "current_story_card_json": '{"title":"太极"}',
    })
    assert len(inputs["payload_json"]) <= 24000
    payload = json.loads(inputs["payload_json"])
    assert payload["conversation_history"][-2:] == messages[-2:]
    assert payload["current_story_card"]["title"] == "太极"
