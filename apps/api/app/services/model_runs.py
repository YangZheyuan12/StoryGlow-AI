from __future__ import annotations

import asyncio
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime
from typing import Protocol

from app.schemas import ModelProxyMessage, ModelRunOut, ModelUsageResponse, ModelUsageTotals
from app.services.entities import ModelRun, ModelUsageAggregate, User


class ModelRunRepository(Protocol):
    async def get(self, model_run_id: str) -> ModelRun | None: ...

    async def create(self, run: ModelRun) -> bool: ...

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
    ) -> None: ...

    async def list_for_user(
        self,
        user_id: str,
        *,
        conversation_id: str | None,
        limit: int,
        offset: int,
    ) -> tuple[list[ModelRun], int]: ...

    async def usage_for_user(
        self, user_id: str, *, conversation_id: str | None
    ) -> ModelUsageAggregate: ...


class InMemoryModelRunRepository:
    def __init__(self) -> None:
        self.runs: dict[str, ModelRun] = {}
        self._lock = asyncio.Lock()

    async def delete_owned(self, conversation_id: str, user_id: str) -> None:
        async with self._lock:
            for key, run in list(self.runs.items()):
                if run.conversation_id == conversation_id and run.user_id == user_id:
                    del self.runs[key]

    async def get(self, model_run_id: str) -> ModelRun | None:
        async with self._lock:
            run = self.runs.get(model_run_id)
            return deepcopy(run) if run is not None else None

    async def create(self, run: ModelRun) -> bool:
        async with self._lock:
            if run.model_run_id in self.runs or any(
                run.workflow_run_id is not None
                and item.workflow_run_id == run.workflow_run_id
                for item in self.runs.values()
            ):
                return False
            self.runs[run.model_run_id] = deepcopy(run)
            return True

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
        async with self._lock:
            run = self.runs.get(model_run_id)
            if run is None:
                raise RuntimeError(f"model run does not exist: {model_run_id}")
            self.runs[model_run_id] = replace(
                run,
                status=status,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
                duration_ms=duration_ms,
                error_code=error_code,
                provider_request_id=provider_request_id,
                response_payload=deepcopy(response_payload),
                updated_at=datetime.now(UTC),
            )

    async def list_for_user(
        self,
        user_id: str,
        *,
        conversation_id: str | None,
        limit: int,
        offset: int,
    ) -> tuple[list[ModelRun], int]:
        async with self._lock:
            items = [
                deepcopy(run)
                for run in self.runs.values()
                if run.user_id == user_id
                and (conversation_id is None or run.conversation_id == conversation_id)
            ]
            items.sort(key=lambda run: (run.created_at, run.model_run_id), reverse=True)
            return items[offset : offset + limit], len(items)

    async def usage_for_user(
        self, user_id: str, *, conversation_id: str | None
    ) -> ModelUsageAggregate:
        async with self._lock:
            items = [
                run
                for run in self.runs.values()
                if run.user_id == user_id
                and (conversation_id is None or run.conversation_id == conversation_id)
            ]
            return ModelUsageAggregate(
                run_count=len(items),
                succeeded_count=sum(run.status == "succeeded" for run in items),
                failed_count=sum(run.status == "failed" for run in items),
                prompt_tokens=sum(run.prompt_tokens or 0 for run in items),
                completion_tokens=sum(run.completion_tokens or 0 for run in items),
                total_tokens=sum(run.total_tokens or 0 for run in items),
            )


class ModelUsageService:
    def __init__(self, runs: ModelRunRepository) -> None:
        self._runs = runs

    async def get(
        self,
        user: User,
        *,
        conversation_id: str | None,
        limit: int,
        offset: int,
    ) -> ModelUsageResponse:
        items, total = await self._runs.list_for_user(
            user.user_id,
            conversation_id=conversation_id,
            limit=limit,
            offset=offset,
        )
        account = await self._runs.usage_for_user(user.user_id, conversation_id=None)
        conversation = (
            await self._runs.usage_for_user(
                user.user_id, conversation_id=conversation_id
            )
            if conversation_id is not None
            else None
        )
        return ModelUsageResponse(
            account=ModelUsageTotals(**account.__dict__),
            conversation=(
                ModelUsageTotals(**conversation.__dict__)
                if conversation is not None
                else None
            ),
            items=[self._to_out(run) for run in items],
            total=total,
        )

    @staticmethod
    def _to_out(run: ModelRun) -> ModelRunOut:
        raw_messages = (run.request_payload or {}).get("messages", [])
        messages: list[ModelProxyMessage] = []
        if isinstance(raw_messages, list):
            for message in raw_messages:
                try:
                    messages.append(ModelProxyMessage.model_validate(message))
                except (TypeError, ValueError):
                    continue
        content = (run.response_payload or {}).get("content")
        return ModelRunOut(
            model_run_id=run.model_run_id,
            conversation_id=run.conversation_id,
            task=run.task,
            model_config_id=run.model_config_id,
            model_name=run.model_name,
            status=run.status,
            prompt_tokens=run.prompt_tokens,
            completion_tokens=run.completion_tokens,
            total_tokens=run.total_tokens,
            duration_ms=run.duration_ms,
            error_code=run.error_code,
            request_messages=messages,
            response_content=content if isinstance(content, str) else None,
            created_at=run.created_at,
        )
