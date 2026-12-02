from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from app.agent.contracts import WorkflowTask


class WorkflowRunStatus(StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class WorkflowRunRecorder(Protocol):
    async def start(
        self,
        *,
        run_id: str,
        conversation_id: str,
        task: WorkflowTask,
        input_summary: str,
        workflow_version: str,
    ) -> None: ...

    async def finish(
        self,
        *,
        run_id: str,
        status: WorkflowRunStatus,
        duration_ms: int,
        error_code: str | None,
    ) -> None: ...


@dataclass
class InMemoryWorkflowRun:
    run_id: str
    conversation_id: str
    task: WorkflowTask
    input_summary: str
    workflow_version: str
    status: WorkflowRunStatus = WorkflowRunStatus.RUNNING
    duration_ms: int | None = None
    error_code: str | None = None


class InMemoryWorkflowRunRecorder:
    def __init__(self) -> None:
        self.runs: dict[str, InMemoryWorkflowRun] = {}

    async def start(
        self,
        *,
        run_id: str,
        conversation_id: str,
        task: WorkflowTask,
        input_summary: str,
        workflow_version: str,
    ) -> None:
        self.runs[run_id] = InMemoryWorkflowRun(
            run_id=run_id,
            conversation_id=conversation_id,
            task=task,
            input_summary=input_summary,
            workflow_version=workflow_version,
        )

    async def finish(
        self,
        *,
        run_id: str,
        status: WorkflowRunStatus,
        duration_ms: int,
        error_code: str | None,
    ) -> None:
        run = self.runs[run_id]
        run.status = status
        run.duration_ms = duration_ms
        run.error_code = error_code
