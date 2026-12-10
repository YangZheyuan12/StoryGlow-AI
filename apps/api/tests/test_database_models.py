from app.models import Base


def test_phase_four_tables_and_indexes_are_registered() -> None:
    assert set(Base.metadata.tables) == {
        "conversations",
        "generation_usage",
        "interactions",
        "published_stories",
        "user_sessions",
        "users",
        "workflow_runs",
    }

    conversations = Base.metadata.tables["conversations"]
    interactions = Base.metadata.tables["interactions"]

    assert {"profile", "answer_slots", "skipped_slots", "messages"} <= set(
        conversations.columns.keys()
    )

    assert {index.name for index in conversations.indexes} >= {
        "ix_conversations_creation_request_id",
        "ix_conversations_created_at",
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
