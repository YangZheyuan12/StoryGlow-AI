from __future__ import annotations

import argparse
import asyncio

from sqlalchemy import delete

from app.core import get_settings
from app.db import create_database_engine, create_session_factory
from app.models import ConversationModel, InteractionModel, WorkflowRunModel

LOCAL_ENVIRONMENTS = {"development", "local", "test"}


async def reset() -> None:
    settings = get_settings()
    if settings.storage_backend != "postgres":
        raise SystemExit("Set STORAGE_BACKEND=postgres before resetting demo data.")
    if settings.app_env.lower() not in LOCAL_ENVIRONMENTS:
        raise SystemExit("Refusing to reset data outside a local/test environment.")

    engine = create_database_engine(settings.database_url)
    try:
        session_factory = create_session_factory(engine)
        async with session_factory() as session, session.begin():
            await session.execute(delete(WorkflowRunModel))
            await session.execute(delete(InteractionModel))
            await session.execute(delete(ConversationModel))
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Delete all local StoryGlow demo data.")
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Confirm deletion. The command is refused without this flag.",
    )
    args = parser.parse_args()
    if not args.yes:
        raise SystemExit("No data deleted. Re-run with --yes to confirm.")
    asyncio.run(reset())
    print("Local demo data reset complete.")


if __name__ == "__main__":
    main()
