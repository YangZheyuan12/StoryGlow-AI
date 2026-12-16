from __future__ import annotations

import argparse
import asyncio

from sqlalchemy import select

from app.core import get_settings
from app.db import create_database_engine, create_session_factory
from app.models import UserModel


async def set_admin(username: str, *, enabled: bool) -> bool:
    settings = get_settings()
    if settings.storage_backend != "postgres":
        raise SystemExit("Set STORAGE_BACKEND=postgres before changing an administrator.")

    normalized = username.strip().lower()
    engine = create_database_engine(settings.database_url)
    try:
        session_factory = create_session_factory(engine)
        async with session_factory() as session, session.begin():
            user = await session.scalar(select(UserModel).where(UserModel.username == normalized))
            if user is None:
                return False
            user.is_admin = enabled
        return True
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Grant or remove StoryGlow's simple unlimited administrator flag."
    )
    parser.add_argument("username", help="Existing StoryGlow username")
    parser.add_argument(
        "--remove",
        action="store_true",
        help="Remove administrator status instead of granting it.",
    )
    args = parser.parse_args()
    enabled = not args.remove
    if not asyncio.run(set_admin(args.username, enabled=enabled)):
        raise SystemExit(f"User not found: {args.username.strip().lower()}")
    status = "administrator" if enabled else "regular user"
    print(f"Updated {args.username.strip().lower()}: {status}")


if __name__ == "__main__":
    main()
