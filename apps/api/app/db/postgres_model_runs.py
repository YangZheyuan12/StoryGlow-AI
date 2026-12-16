from __future__ import annotations

from sqlalchemy import case, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import ModelRunModel
from app.services.entities import ModelRun, ModelUsageAggregate


class PostgresModelRunRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def get(self, model_run_id: str) -> ModelRun | None:
        async with self._session_factory() as session:
            model = await session.scalar(
                select(ModelRunModel).where(ModelRunModel.id == model_run_id)
            )
            return self._to_entity(model) if model is not None else None

    async def create(self, run: ModelRun) -> bool:
        statement = (
            insert(ModelRunModel)
            .values(**self._values(run))
            .on_conflict_do_nothing()
            .returning(ModelRunModel.id)
        )
        async with self._session_factory() as session, session.begin():
            return await session.scalar(statement) is not None

    async def finish(
        self,
        model_run_id: str,
        *,
        status: str,
        prompt_tokens: int | None,
        completion_tokens: int | None,
        total_tokens: int | None,
        duration_ms: int,
        error_code: str | None,
        provider_request_id: str | None,
        response_payload: dict[str, object] | None,
    ) -> None:
        async with self._session_factory() as session, session.begin():
            result = await session.execute(
                update(ModelRunModel)
                .where(ModelRunModel.id == model_run_id)
                .values(
                    status=status,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    total_tokens=total_tokens,
                    duration_ms=duration_ms,
                    error_code=error_code,
                    provider_request_id=provider_request_id,
                    response_payload=response_payload,
                )
            )
            if result.rowcount != 1:
                raise RuntimeError(f"model run does not exist: {model_run_id}")

    async def list_for_user(
        self,
        user_id: str,
        *,
        conversation_id: str | None,
        limit: int,
        offset: int,
    ) -> tuple[list[ModelRun], int]:
        filters = [ModelRunModel.user_id == user_id]
        if conversation_id is not None:
            filters.append(ModelRunModel.conversation_id == conversation_id)
        statement = (
            select(ModelRunModel)
            .where(*filters)
            .order_by(ModelRunModel.created_at.desc(), ModelRunModel.id.desc())
            .limit(limit)
            .offset(offset)
        )
        async with self._session_factory() as session:
            models = (await session.scalars(statement)).all()
            total = await session.scalar(
                select(func.count(ModelRunModel.id)).where(*filters)
            )
            return [self._to_entity(model) for model in models], int(total or 0)

    async def usage_for_user(
        self, user_id: str, *, conversation_id: str | None
    ) -> ModelUsageAggregate:
        filters = [ModelRunModel.user_id == user_id]
        if conversation_id is not None:
            filters.append(ModelRunModel.conversation_id == conversation_id)
        statement = select(
            func.count(ModelRunModel.id),
            func.sum(case((ModelRunModel.status == "succeeded", 1), else_=0)),
            func.sum(case((ModelRunModel.status == "failed", 1), else_=0)),
            func.coalesce(func.sum(ModelRunModel.prompt_tokens), 0),
            func.coalesce(func.sum(ModelRunModel.completion_tokens), 0),
            func.coalesce(func.sum(ModelRunModel.total_tokens), 0),
        ).where(*filters)
        async with self._session_factory() as session:
            row = (await session.execute(statement)).one()
        return ModelUsageAggregate(
            run_count=int(row[0] or 0),
            succeeded_count=int(row[1] or 0),
            failed_count=int(row[2] or 0),
            prompt_tokens=int(row[3] or 0),
            completion_tokens=int(row[4] or 0),
            total_tokens=int(row[5] or 0),
        )

    @staticmethod
    def _values(run: ModelRun) -> dict[str, object]:
        return {
            "id": run.model_run_id,
            "user_id": run.user_id,
            "conversation_id": run.conversation_id,
            "workflow_run_id": run.workflow_run_id,
            "request_id": run.request_id,
            "task": run.task,
            "model_config_id": run.model_config_id,
            "model_name": run.model_name,
            "status": run.status,
            "prompt_tokens": run.prompt_tokens,
            "completion_tokens": run.completion_tokens,
            "total_tokens": run.total_tokens,
            "duration_ms": run.duration_ms,
            "error_code": run.error_code,
            "provider_request_id": run.provider_request_id,
            "request_payload": run.request_payload,
            "response_payload": run.response_payload,
        }

    @staticmethod
    def _to_entity(model: ModelRunModel) -> ModelRun:
        return ModelRun(
            model_run_id=model.id,
            user_id=model.user_id,
            conversation_id=model.conversation_id,
            workflow_run_id=model.workflow_run_id,
            request_id=model.request_id,
            task=model.task,
            model_config_id=model.model_config_id,
            model_name=model.model_name,
            status=model.status,
            prompt_tokens=model.prompt_tokens,
            completion_tokens=model.completion_tokens,
            total_tokens=model.total_tokens,
            duration_ms=model.duration_ms,
            error_code=model.error_code,
            provider_request_id=model.provider_request_id,
            request_payload=model.request_payload,
            response_payload=model.response_payload,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )
