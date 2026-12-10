from __future__ import annotations

from sqlalchemy import delete, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import GenerationUsageModel


class PostgresQuotaRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    @staticmethod
    def _owner_filter(device_id: str | None, user_id: str | None):
        conditions = []
        if device_id is not None:
            conditions.append(GenerationUsageModel.device_id == device_id)
        if user_id is not None:
            conditions.append(GenerationUsageModel.user_id == user_id)
        return or_(*conditions)

    async def reserve(
        self, *, device_id: str, user_id: str | None, conversation_id: str, limit: int
    ) -> bool | None:
        async with self._session_factory() as session, session.begin():
            # Serialize concurrent reservations for the same device (and account) so two
            # requests cannot both observe the last free slot. Locks are always taken in
            # the same order, so they cannot deadlock.
            await session.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"d:{device_id}"}
            )
            if user_id is not None:
                await session.execute(
                    text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"u:{user_id}"}
                )
            if await session.get(GenerationUsageModel, conversation_id) is not None:
                return False
            count = await session.scalar(
                select(func.count())
                .select_from(GenerationUsageModel)
                .where(self._owner_filter(device_id, user_id))
            )
            if (count or 0) >= limit:
                return None
            session.add(
                GenerationUsageModel(
                    conversation_id=conversation_id, device_id=device_id, user_id=user_id
                )
            )
            return True

    async def release(self, conversation_id: str) -> None:
        async with self._session_factory() as session, session.begin():
            await session.execute(
                delete(GenerationUsageModel).where(
                    GenerationUsageModel.conversation_id == conversation_id
                )
            )

    async def used(self, *, device_id: str | None, user_id: str | None) -> int:
        if device_id is None and user_id is None:
            return 0
        async with self._session_factory() as session:
            count = await session.scalar(
                select(func.count())
                .select_from(GenerationUsageModel)
                .where(self._owner_filter(device_id, user_id))
            )
            return count or 0
