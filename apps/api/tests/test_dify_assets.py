import json
from pathlib import Path

import yaml

from app.agent.contracts import (
    AGENT_WORKFLOW_VERSION,
    AgentOutputEnvelope,
    AnalyzeTurnData,
    ComposeQuestionData,
    VerifyDraftData,
    WorkflowTask,
    WriteDraftData,
)

ROOT_DIR = Path(__file__).resolve().parents[3]
DIFY_DIR = ROOT_DIR / "dify"

ORIGINAL_START_INPUTS = {
    WorkflowTask.ANALYZE_TURN: {
        "answers_json",
        "answer_slots_json",
        "profile_json",
        "conversation_history_json",
        "current_story_card_json",
        "intent",
        "schema_version",
    },
    WorkflowTask.COMPOSE_QUESTION: {
        "answers_json",
        "answer_slots_json",
        "facts_json",
        "missing_slots_json",
        "profile_json",
        "follow_up_index",
        "schema_version",
    },
    WorkflowTask.WRITE_DRAFT: {"story_card_json", "style", "schema_version"},
    WorkflowTask.VERIFY_DRAFT: {"story_card_json", "draft", "schema_version"},
}

PROXY_NODE_TYPES = {
    "start",
    "if-else",
    "template-transform",
    "http-request",
    "code",
    "llm",
    "variable-aggregator",
    "end",
}

SAMPLE_OUTPUTS = {
    WorkflowTask.ANALYZE_TURN: {
        "facts": {
            "title": "一次难忘的散步",
            "event": "我和家人在公园散步。",
            "action": "我们沿着湖边慢慢走。",
            "result": "大家都放松了下来。",
            "feeling": "很温暖",
        },
        "missing_slots": [],
        "ready_to_generate": True,
        "estimated_draft_chars": 620,
        "reply": "故事卡已经整理好了，您可以打开看看，也可以继续聊。",
        "safety_flag": "safe",
    },
    WorkflowTask.COMPOSE_QUESTION: {
        "question": {"slot": "action", "text": "当时您具体做了什么？"}
    },
    WorkflowTask.WRITE_DRAFT: {"content": "那天，我们一起沿着湖边散步。"},
    WorkflowTask.VERIFY_DRAFT: {"status": "passed", "issues": []},
}

OUTPUT_MODELS = {
    WorkflowTask.ANALYZE_TURN: AnalyzeTurnData,
    WorkflowTask.COMPOSE_QUESTION: ComposeQuestionData,
    WorkflowTask.WRITE_DRAFT: WriteDraftData,
    WorkflowTask.VERIFY_DRAFT: VerifyDraftData,
}


def _load_workflow(task: WorkflowTask) -> dict[str, object]:
    path = DIFY_DIR / "workflows" / f"{task.value.replace('_', '-')}-v1.0.0.yml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def test_workflow_exports_are_parseable_and_versioned() -> None:
    for task in WorkflowTask:
        workflow = _load_workflow(task)

        assert workflow["kind"] == "app"
        assert workflow["app"]["mode"] == "workflow"
        assert AGENT_WORKFLOW_VERSION in workflow["app"]["name"]
        nodes = workflow["workflow"]["graph"]["nodes"]
        assert len(nodes) == len(PROXY_NODE_TYPES)
        assert {node["data"]["type"] for node in nodes} == PROXY_NODE_TYPES
        start = next(node for node in nodes if node["data"]["type"] == "start")
        variables = {item["variable"]: item for item in start["data"]["variables"]}
        assert ORIGINAL_START_INPUTS[task] <= variables.keys()
        assert variables["model_proxy_token"]["required"] is False


def test_workflow_exports_route_user_models_through_the_backend_proxy() -> None:
    for task in WorkflowTask:
        workflow = _load_workflow(task)
        nodes = workflow["workflow"]["graph"]["nodes"]
        by_type = {node["data"]["type"]: node for node in nodes}

        environment = workflow["workflow"]["environment_variables"]
        assert [item["name"] for item in environment] == ["model_proxy_url"]
        assert environment[0]["selector"] == ["env", "model_proxy_url"]
        assert environment[0]["value"].endswith(
            "/api/v1/internal/model-proxy/chat-completions"
        )

        route = by_type["if-else"]["data"]
        condition = route["cases"][0]["conditions"][0]
        assert condition["variable_selector"] == ["start", "model_proxy_token"]
        assert condition["comparison_operator"] == "not empty"

        template = by_type["template-transform"]["data"]
        assert '"messages"' in template["template"]
        assert "| tojson" in template["template"]
        assert f'task=\"{task.value}\"' in template["template"] or (
            f'\"task\":\"{task.value}\"' in template["template"]
        )
        if task is WorkflowTask.ANALYZE_TURN:
            assert "never return null" in template["template"]
            assert "待整理的故事" in template["template"]

        request = by_type["http-request"]["data"]
        assert request["method"].lower() == "post"
        assert request["url"] == "{{#env.model_proxy_url#}}"
        assert request["authorization"] == {"type": "no-auth", "config": None}
        assert "Authorization:Bearer {{#start.model_proxy_token#}}" in request["headers"]
        assert request["body"]["type"] == "raw-text"
        assert request["body"]["data"][0]["value"] == (
            "{{#request-template.output#}}"
        )

        extractor = by_type["code"]["data"]
        assert extractor["outputs"] == {"result": {"type": "string", "children": None}}
        assert {item["variable"] for item in extractor["variables"]} == {
            "body",
            "status_code",
        }

        merger = by_type["variable-aggregator"]["data"]
        assert merger["output_type"] == "string"
        assert merger["variables"] == [["extract-result", "result"], ["llm", "text"]]
        end = by_type["end"]["data"]
        assert end["outputs"] == [
            {"value_selector": ["result-merge", "output"], "variable": "result"}
        ]


def test_proxy_result_extraction_preserves_the_existing_agent_contract() -> None:
    for task in WorkflowTask:
        workflow = _load_workflow(task)
        extractor = next(
            node
            for node in workflow["workflow"]["graph"]["nodes"]
            if node["data"]["type"] == "code"
        )
        envelope_json = json.dumps(
            {
                "schema_version": AGENT_WORKFLOW_VERSION,
                "ok": True,
                "task": task.value,
                "data": SAMPLE_OUTPUTS[task],
                "error": None,
            },
            ensure_ascii=False,
        )
        namespace: dict[str, object] = {}
        exec(extractor["data"]["code"], namespace)  # noqa: S102 - repository-owned DSL
        extracted = namespace["main"](
            json.dumps({"content": envelope_json}, ensure_ascii=False), 200
        )

        envelope = AgentOutputEnvelope.model_validate_json(extracted["result"])
        assert envelope.task is task
        OUTPUT_MODELS[task].model_validate(envelope.data)


def test_schema_and_prompts_share_backend_contract_version() -> None:
    schema = json.loads(
        (DIFY_DIR / "schemas" / "agent-output.schema.json").read_text(encoding="utf-8")
    )
    assert schema["properties"]["schema_version"]["const"] == AGENT_WORKFLOW_VERSION
    assert set(schema["properties"]["task"]["enum"]) == {
        task.value for task in WorkflowTask
    }

    prompt_paths = [
        DIFY_DIR / "prompts" / "fact-extractor.md",
        DIFY_DIR / "prompts" / "question-writer.md",
        DIFY_DIR / "prompts" / "story-writer.md",
        DIFY_DIR / "prompts" / "fact-checker.md",
    ]
    for path in prompt_paths:
        assert f"Contract version: `{AGENT_WORKFLOW_VERSION}`" in path.read_text(
            encoding="utf-8"
        )
