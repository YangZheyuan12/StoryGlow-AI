from __future__ import annotations

import json
import tomllib
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[3]
API_DIR = ROOT_DIR / "apps" / "api"

EXPECTED_WORKFLOWS = {
    "analyze-turn-v1.0.0.yml",
    "compose-question-v1.0.0.yml",
    "verify-draft-v1.0.0.yml",
    "write-draft-v1.0.0.yml",
}
EXPECTED_EXAMPLES = {
    "create-conversation-request.json",
    "submit-turn-request.json",
    "organize-request.json",
    "skip-request.json",
    "update-story-card-request.json",
    "confirm-story-card-request.json",
    "generate-draft-request.json",
    "complete-conversation-request.json",
    "error-response.json",
}
DIFY_SECRET_NAMES = {
    "DIFY_API_KEY",
    "DIFY_ANALYZE_TURN_API_KEY",
    "DIFY_COMPOSE_QUESTION_API_KEY",
    "DIFY_WRITE_DRAFT_API_KEY",
    "DIFY_VERIFY_DRAFT_API_KEY",
}


def _dotenv_values(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", maxsplit=1)
        values[name.strip()] = value.strip()
    return values


def validate_delivery() -> list[str]:
    checks: list[str] = []

    env_path = ROOT_DIR / ".env.example"
    env_values = _dotenv_values(env_path)
    missing_secrets = DIFY_SECRET_NAMES - env_values.keys()
    assert not missing_secrets, f".env.example is missing keys: {sorted(missing_secrets)}"
    populated_secrets = {name for name in DIFY_SECRET_NAMES if env_values[name]}
    assert not populated_secrets, ".env.example must not contain Dify credentials"
    checks.append("secret-free environment template")

    workflow_dir = ROOT_DIR / "dify" / "workflows"
    workflow_names = {path.name for path in workflow_dir.glob("*.yml")}
    assert EXPECTED_WORKFLOWS <= workflow_names, "Dify workflow exports are incomplete"
    checks.append("four versioned Dify workflow exports")

    migration_files = list((API_DIR / "migrations" / "versions").glob("*.py"))
    assert migration_files, "database migration is missing"
    checks.append("database migration")

    example_dir = ROOT_DIR / "contracts" / "examples"
    example_names = {path.name for path in example_dir.glob("*.json")}
    assert EXPECTED_EXAMPLES <= example_names, "API example requests are incomplete"
    checks.append("API request and error examples")

    project = tomllib.loads((API_DIR / "pyproject.toml").read_text(encoding="utf-8"))
    openapi = json.loads((ROOT_DIR / "contracts" / "openapi.json").read_text(encoding="utf-8"))
    assert openapi["info"]["version"] == project["project"]["version"], (
        "OpenAPI and package versions do not match"
    )
    checks.append(f"OpenAPI {openapi['info']['version']}")

    demo = json.loads(
        (ROOT_DIR / "content" / "examples" / "retirement-dance.json").read_text(
            encoding="utf-8"
        )
    )
    assert len(demo.get("answers", [])) >= 4, "fixed demo story needs four fact fields"
    assert (API_DIR / "scripts" / "demo_mock_flow.py").is_file(), "demo script is missing"
    assert (ROOT_DIR / "docs" / "demo-runbook.md").is_file(), "demo runbook is missing"
    checks.append("fixed demo data, script, and runbook")

    return checks


def main() -> None:
    checks = validate_delivery()
    print("StoryGlow delivery package is complete:")
    for check in checks:
        print(f"- {check}")


if __name__ == "__main__":
    main()
