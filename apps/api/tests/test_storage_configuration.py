import pytest
from fastapi.testclient import TestClient

from app.core import Settings
from app.main import create_app
from app.services.repositories import InMemoryConversationRepository


def test_dify_defaults_to_separate_questions_and_supports_legacy_mode(monkeypatch) -> None:
    monkeypatch.delenv("DIFY_WORKFLOW_MODE", raising=False)
    assert Settings(_env_file=None).dify_workflow_mode == "four_branch"
    monkeypatch.setenv("DIFY_WORKFLOW_MODE", "three_branch")
    assert Settings(_env_file=None).dify_workflow_mode == "three_branch"


def test_analysis_question_reuse_experiment_is_opt_in(monkeypatch) -> None:
    monkeypatch.delenv("REUSE_ANALYSIS_QUESTION_FOR_CUSTOM_MODELS", raising=False)
    assert not Settings(_env_file=None).reuse_analysis_question_for_custom_models
    monkeypatch.setenv("REUSE_ANALYSIS_QUESTION_FOR_CUSTOM_MODELS", "true")
    assert Settings(_env_file=None).reuse_analysis_question_for_custom_models


def test_memory_storage_is_the_safe_default() -> None:
    settings = Settings(_env_file=None)

    assert settings.storage_backend == "memory"


def test_enabled_model_proxy_requires_a_strong_signing_key() -> None:
    settings = Settings(
        _env_file=None,
        storage_backend="memory",
        agent_backend="mock",
        model_proxy_enabled=True,
        model_proxy_signing_key="too-short",
    )

    with pytest.raises(RuntimeError, match="at least 32 bytes"):
        create_app(settings=settings)


def test_app_can_be_constructed_explicitly_in_memory_mode() -> None:
    application = create_app(settings=Settings(storage_backend="memory", _env_file=None))
    service = application.state.conversation_service

    assert isinstance(service._repository, InMemoryConversationRepository)
    assert application.state.database_engine is None


def test_local_dify_without_database() -> None:
    settings = Settings(
        app_env="development", storage_backend="memory", agent_backend="dify",
        dify_api_key="test-key", _env_file=None,
    )
    with TestClient(create_app(settings=settings)) as client:
        assert client.app.state.database_engine is None
        assert client.app.state.agent_backend == "dify"
        assert client.get("/health").status_code == 200


def test_production_dify_requires_persistent_workflow_run_tracking() -> None:
    settings = Settings(
        app_env="production",
        storage_backend="memory",
        agent_backend="dify",
        dify_api_key="test-key",
        _env_file=None,
    )

    with pytest.raises(RuntimeError, match="requires STORAGE_BACKEND=postgres"):
        create_app(settings=settings)


def test_dify_contract_version_mismatch_fails_at_startup() -> None:
    settings = Settings(
        storage_backend="postgres",
        agent_backend="dify",
        dify_api_key="test-key",
        dify_workflow_version="2.0.0",
        _env_file=None,
    )

    with pytest.raises(RuntimeError, match="does not match"):
        create_app(settings=settings)


def test_dify_mode_can_use_one_shared_workflow_key() -> None:
    settings = Settings(
        storage_backend="postgres",
        agent_backend="dify",
        database_url="postgresql+asyncpg://unused:unused@localhost:5432/unused",
        dify_api_key="shared-test-key",
        _env_file=None,
    )

    with TestClient(create_app(settings=settings)) as client:
        assert client.get("/health").status_code == 200
        assert client.app.state.agent_backend == "dify"
