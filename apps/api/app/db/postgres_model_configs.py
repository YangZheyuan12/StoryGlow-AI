from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import delete, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import UserModelConfigModel
from app.services.entities import UserModelConfig


class PostgresModelConfigRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def list_for_user(self, user_id: str) -> list[UserModelConfig]:
        async with self._session_factory() as session:
            models = await session.scalars(
                select(UserModelConfigModel)
                .where(UserModelConfigModel.user_id == user_id)
                .order_by(
                    UserModelConfigModel.is_default.desc(),
                    UserModelConfigModel.created_at,
                    UserModelConfigModel.id,
                )
            )
            return [self._to_entity(model) for model in models]

    async def get(self, user_id: str, model_config_id: str) -> UserModelConfig | None:
        async with self._session_factory() as session:
            model = await session.scalar(
                select(UserModelConfigModel).where(
                    UserModelConfigModel.id == model_config_id,
                    UserModelConfigModel.user_id == user_id,
                )
            )
            return self._to_entity(model) if model is not None else None

    async def create(self, config: UserModelConfig) -> bool:
        try:
            async with self._session_factory() as session, session.begin():
                await self._lock_user(session, config.user_id)
                if config.is_default:
                    await self._clear_default(session, config.user_id)
                await session.execute(
                    insert(UserModelConfigModel).values(**self._values(config))
                )
                return True
        except IntegrityError:
            # The transaction rollback also restores the previous default when the
            # display-name uniqueness constraint rejects this insert.
            return False

    async def update(self, config: UserModelConfig) -> bool:
        try:
            async with self._session_factory() as session, session.begin():
                await self._lock_user(session, config.user_id)
                if config.is_default:
                    await self._clear_default(session, config.user_id)
                result = await session.execute(
                    update(UserModelConfigModel)
                    .where(
                        UserModelConfigModel.id == config.model_config_id,
                        UserModelConfigModel.user_id == config.user_id,
                    )
                    .values(**self._values(config, include_identity=False))
                )
                return result.rowcount == 1
        except IntegrityError:
            return False

    async def delete(self, user_id: str, model_config_id: str) -> bool:
        async with self._session_factory() as session, session.begin():
            await self._lock_user(session, user_id)
            result = await session.execute(
                delete(UserModelConfigModel).where(
                    UserModelConfigModel.id == model_config_id,
                    UserModelConfigModel.user_id == user_id,
                )
            )
            return result.rowcount == 1

    async def set_default(
        self, user_id: str, model_config_id: str
    ) -> UserModelConfig | None:
        async with self._session_factory() as session, session.begin():
            await self._lock_user(session, user_id)
            model = await session.scalar(
                select(UserModelConfigModel).where(
                    UserModelConfigModel.id == model_config_id,
                    UserModelConfigModel.user_id == user_id,
                )
            )
            if model is None:
                return None
            await self._clear_default(session, user_id)
            model.is_default = True
            model.updated_at = datetime.now(UTC)
            await session.flush()
            return self._to_entity(model)

    @staticmethod
    async def _lock_user(session: AsyncSession, user_id: str) -> None:
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
            {"key": f"model-configs:{user_id}"},
        )

    @staticmethod
    async def _clear_default(session: AsyncSession, user_id: str) -> None:
        await session.execute(
            update(UserModelConfigModel)
            .where(
                UserModelConfigModel.user_id == user_id,
                UserModelConfigModel.is_default.is_(True),
            )
            .values(is_default=False)
        )

    @staticmethod
    def _values(
        config: UserModelConfig, *, include_identity: bool = True
    ) -> dict[str, object]:
        values: dict[str, object] = {
            "user_id": config.user_id,
            "display_name": config.display_name,
            "base_url": config.base_url,
            "api_key_ciphertext": config.api_key_ciphertext,
            "api_key_hint": config.api_key_hint,
            "model_name": config.model_name,
            "api_format": config.api_format,
            "json_mode": config.json_mode,
            "timeout_seconds": config.timeout_seconds,
            "is_default": config.is_default,
            "enabled": config.enabled,
            "created_at": config.created_at,
            "updated_at": config.updated_at,
        }
        if include_identity:
            values["id"] = config.model_config_id
        return values

    @staticmethod
    def _to_entity(model: UserModelConfigModel) -> UserModelConfig:
        return UserModelConfig(
            model_config_id=model.id,
            user_id=model.user_id,
            display_name=model.display_name,
            base_url=model.base_url,
            api_key_ciphertext=model.api_key_ciphertext,
            api_key_hint=model.api_key_hint or "••••",
            model_name=model.model_name,
            api_format=model.api_format,
            json_mode=model.json_mode,
            timeout_seconds=model.timeout_seconds,
            is_default=model.is_default,
            enabled=model.enabled,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
