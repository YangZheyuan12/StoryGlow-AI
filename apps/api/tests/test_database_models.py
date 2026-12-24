from app.models import Base


def test_model_routing_tables_and_indexes_are_registered() -> None:
    assert set(Base.metadata.tables) == {
        "conversations",
        "generation_usage",
        "interactions",
        "material_favorites",
        "model_runs",
        "published_stories",
        "social_notifications",
        "story_comments",
        "story_likes",
        "story_reports",
        "user_blocks",
        "user_model_configs",
        "user_sessions",
        "users",
        "workflow_runs",
    }

    conversations = Base.metadata.tables["conversations"]
    interactions = Base.metadata.tables["interactions"]
    model_configs = Base.metadata.tables["user_model_configs"]
    model_runs = Base.metadata.tables["model_runs"]
    users = Base.metadata.tables["users"]

    assert {"profile", "answer_slots", "skipped_slots", "messages", "model_config_id"} <= set(
        conversations.columns.keys()
    )
    assert "is_admin" in users.columns
    assert {
        "base_url",
        "api_key_ciphertext",
        "api_key_hint",
        "model_name",
        "is_default",
    } <= set(model_configs.columns.keys())
    assert {
        "workflow_run_id",
        "request_id",
        "prompt_tokens",
        "completion_tokens",
        "total_tokens",
        "request_payload",
        "response_payload",
    } <= set(model_runs.columns.keys())

    assert {index.name for index in conversations.indexes} >= {
        "ix_conversations_creation_request_id",
        "ix_conversations_created_at",
        "ix_conversations_model_config_id",
    }
    assert {index.name for index in interactions.indexes} >= {
        "ix_interactions_conversation_id",
        "ix_interactions_created_at",
        "ix_interactions_conversation_sequence",
    }
    assert {constraint.name for constraint in interactions.constraints} >= {
        "uq_interactions_request",
        "uq_interactions_sequence",
    }
    assert {index.name for index in model_configs.indexes} >= {
        "ix_user_model_configs_user_id",
        "uq_user_model_configs_default_per_user",
    }
    assert {constraint.name for constraint in model_configs.constraints} >= {
        "ck_user_model_configs_timeout_seconds",
        "uq_user_model_configs_display_name",
    }
    assert {
        foreign_key.target_fullname for foreign_key in conversations.c.model_config_id.foreign_keys
    } == {"user_model_configs.id"}
    assert {index.name for index in model_runs.indexes} >= {
        "ix_model_runs_conversation_id",
        "ix_model_runs_created_at",
        "ix_model_runs_model_config_id",
        "ix_model_runs_request_id",
        "ix_model_runs_status",
        "ix_model_runs_task",
        "ix_model_runs_user_id",
    }
    assert {constraint.name for constraint in model_runs.constraints} >= {
        "ck_model_runs_prompt_tokens",
        "ck_model_runs_completion_tokens",
        "ck_model_runs_total_tokens",
    }
    assert {
        foreign_key.target_fullname
        for column in ("user_id", "conversation_id", "workflow_run_id", "model_config_id")
        for foreign_key in model_runs.c[column].foreign_keys
    } == {
        "users.id",
        "conversations.id",
        "workflow_runs.id",
        "user_model_configs.id",
    }
