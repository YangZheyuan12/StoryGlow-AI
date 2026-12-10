import json
from pathlib import Path

from app.main import app

ROOT_DIR = Path(__file__).resolve().parents[3]
OPENAPI_PATH = ROOT_DIR / "contracts" / "openapi.json"
EXPECTED_OPERATIONS = {
    ("/api/v1/conversations", "post"): "createConversation",
    ("/api/v1/conversations/{conversation_id}", "get"): "getConversation",
    ("/api/v1/conversations/{conversation_id}/turns", "post"): "submitConversationTurn",
    ("/api/v1/conversations/{conversation_id}/skip", "post"): "skipConversationQuestion",
    ("/api/v1/conversations/{conversation_id}/organize", "post"): "organizeConversation",
    ("/api/v1/conversations/{conversation_id}/story-card", "patch"): "updateStoryCard",
    (
        "/api/v1/conversations/{conversation_id}/story-card/confirm",
        "post",
    ): "confirmStoryCard",
    ("/api/v1/conversations/{conversation_id}/draft", "post"): "generateDraft",
    ("/api/v1/conversations/{conversation_id}/complete", "post"): "completeConversation",
}


def test_committed_openapi_matches_application() -> None:
    committed = json.loads(OPENAPI_PATH.read_text(encoding="utf-8"))
    assert committed == app.openapi()


def test_operation_ids_are_stable_and_unique() -> None:
    schema = app.openapi()
    operation_ids = []

    for (path, method), expected_id in EXPECTED_OPERATIONS.items():
        operation = schema["paths"][path][method]
        assert operation["operationId"] == expected_id
        operation_ids.append(operation["operationId"])

    assert len(operation_ids) == len(set(operation_ids))


def test_mutations_document_version_request_id_and_unified_errors() -> None:
    schema = app.openapi()
    components = schema["components"]["schemas"]

    for (path, method), operation_id in EXPECTED_OPERATIONS.items():
        if method == "get":
            continue

        operation = schema["paths"][path][method]
        request_schema = operation["requestBody"]["content"]["application/json"]["schema"]
        model_name = request_schema["$ref"].rsplit("/", maxsplit=1)[-1]
        properties = components[model_name]["properties"]
        assert "request_id" in properties, operation_id
        if operation_id != "createConversation":
            assert "expected_version" in properties, operation_id

        assert operation["responses"]["422"]["content"]["application/json"]["schema"] == {
            "$ref": "#/components/schemas/ErrorResponse"
        }
        assert operation["responses"]["500"]["content"]["application/json"]["schema"] == {
            "$ref": "#/components/schemas/ErrorResponse"
        }
