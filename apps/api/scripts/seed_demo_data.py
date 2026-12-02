from __future__ import annotations

import asyncio
import json
from pathlib import Path
from uuid import uuid4

from app.agent.mock_gateway import MockAgentGateway
from app.core import get_settings
from app.db import (
    PostgresConversationRepository,
    create_database_engine,
    create_session_factory,
)
from app.services.conversation import ConversationService

ROOT_DIR = Path(__file__).resolve().parents[3]
DEMO_PATH = ROOT_DIR / "content" / "examples" / "retirement-dance.json"


async def seed() -> str:
    settings = get_settings()
    if settings.storage_backend != "postgres":
        raise SystemExit("Set STORAGE_BACKEND=postgres before seeding demo data.")

    story = json.loads(DEMO_PATH.read_text(encoding="utf-8"))
    engine = create_database_engine(settings.database_url)
    try:
        service = ConversationService(
            PostgresConversationRepository(create_session_factory(engine)),
            MockAgentGateway(),
        )
        conversation = await service.create(uuid4())
        for answer in story["answers"]:
            conversation = await service.submit_turn(
                conversation.conversation_id,
                request_id=uuid4(),
                expected_version=conversation.version,
                answer=answer,
            )
        conversation = await service.confirm_story_card(
            conversation.conversation_id,
            request_id=uuid4(),
            expected_version=conversation.version,
        )
        conversation = await service.generate_draft(
            conversation.conversation_id,
            request_id=uuid4(),
            expected_version=conversation.version,
        )
        return conversation.conversation_id
    finally:
        await engine.dispose()


def main() -> None:
    conversation_id = asyncio.run(seed())
    print(f"Seeded demo conversation: {conversation_id}")


if __name__ == "__main__":
    main()
