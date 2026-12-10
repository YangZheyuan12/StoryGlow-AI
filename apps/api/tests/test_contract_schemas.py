import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.schemas import (
    CompleteConversationRequest,
    ConfirmStoryCardRequest,
    ConversationResponse,
    CreateConversationRequest,
    ErrorResponse,
    GenerateDraftRequest,
    OrganizeConversationRequest,
    SkipQuestionRequest,
    SubmitTurnRequest,
    UpdateStoryCardRequest,
)

EXAMPLES_DIR = Path(__file__).resolve().parents[3] / "contracts" / "examples"


def load_example(filename: str) -> object:
    return json.loads((EXAMPLES_DIR / filename).read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "filename",
    [
        "interaction-response.json",
        "review-response.json",
        "draft-response.json",
        "complete-response.json",
    ],
)
def test_conversation_response_examples_match_contract(filename: str) -> None:
    ConversationResponse.model_validate(load_example(filename))


def test_request_examples_match_contract() -> None:
    CreateConversationRequest.model_validate(load_example("create-conversation-request.json"))
    SubmitTurnRequest.model_validate(load_example("submit-turn-request.json"))
    OrganizeConversationRequest.model_validate(load_example("organize-request.json"))
    SkipQuestionRequest.model_validate(load_example("skip-request.json"))
    UpdateStoryCardRequest.model_validate(load_example("update-story-card-request.json"))
    ConfirmStoryCardRequest.model_validate(load_example("confirm-story-card-request.json"))
    GenerateDraftRequest.model_validate(load_example("generate-draft-request.json"))
    CompleteConversationRequest.model_validate(load_example("complete-conversation-request.json"))


def test_error_example_matches_contract() -> None:
    ErrorResponse.model_validate(load_example("error-response.json"))


def test_blank_answer_is_rejected() -> None:
    payload = load_example("submit-turn-request.json")
    assert isinstance(payload, dict)
    payload["answer"] = "   "

    with pytest.raises(ValidationError):
        SubmitTurnRequest.model_validate(payload)


def test_state_rejects_an_action_from_another_state() -> None:
    payload = load_example("review-response.json")
    assert isinstance(payload, dict)
    payload["actions"] = [{"type": "submit", "label": "提交"}]

    with pytest.raises(ValidationError):
        ConversationResponse.model_validate(payload)
