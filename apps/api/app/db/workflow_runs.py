from __future__ import annotations

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent.contracts import WorkflowTask
from app.agent.run_recorder import WorkflowRunStatus
from app.models import WorkflowRunModel


class PostgresWorkflowRunRecorder:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def start(
        self,
        *,
        run_id: str,
        conversation_id: str,
        task: WorkflowTask,
        input_summary: str,
        workflow_version: str,
    ) -> None:
        async with self._session_factory() as session, session.begin():
            session.add(
                WorkflowRunModel(
                    id=run_id,
                    conversation_id=conversation_id,
                    task=task.value,
                    status=WorkflowRunStatus.RUNNING.value,
                    input_summary=input_summary,
                    workflow_version=workflow_version,
                )
            )

    async def finish(
        self,
        *,
        run_id: str,
        status: WorkflowRunStatus,
        duration_ms: int,
        error_code: str | None,
    ) -> None:
        async with self._session_factory() as session, session.begin():
            result = await session.execute(
                update(WorkflowRunModel)
                .where(WorkflowRunModel.id == run_id)
                .values(
                    status=status.value,
                    duration_ms=duration_ms,
                    error_code=error_code,
                )
            )
            if result.rowcount != 1:
                raise RuntimeError(f"workflow run does not exist: {run_id}")
