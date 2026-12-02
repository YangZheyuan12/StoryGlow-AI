import json
from pathlib import Path

import yaml

from app.agent.contracts import AGENT_WORKFLOW_VERSION, WorkflowTask

ROOT_DIR = Path(__file__).resolve().parents[3]
DIFY_DIR = ROOT_DIR / "dify"


def test_workflow_exports_are_parseable_and_versioned() -> None:
    for task in WorkflowTask:
        path = DIFY_DIR / "workflows" / f"{task.value.replace('_', '-')}-v1.0.0.yml"
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))

        assert workflow["kind"] == "app"
        assert workflow["app"]["mode"] == "workflow"
        assert AGENT_WORKFLOW_VERSION in workflow["app"]["name"]
        nodes = workflow["workflow"]["graph"]["nodes"]
        assert {node["data"]["type"] for node in nodes} == {"start", "llm", "end"}
        start = next(node for node in nodes if node["data"]["type"] == "start")
        variables = {item["variable"] for item in start["data"]["variables"]}
        assert "schema_version" in variables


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
