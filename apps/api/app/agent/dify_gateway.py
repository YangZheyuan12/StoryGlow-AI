from __future__ import annotations

import json
from time import monotonic
from typing import TypeVar
from uuid import uuid4

from pydantic import BaseModel, ValidationError

from app.agent.contracts import (
    AGENT_WORKFLOW_VERSION,
    AgentOutputEnvelope,
    AnalyzeTurnData,
    ComposeQuestionData,
    VerifyDraftData,
    WorkflowTask,
    WriteDraftData,
)
from app.agent.dify_client import DifyClient
from app.agent.errors import AgentGatewayError, DifyOutputError
from app.agent.run_recorder import WorkflowRunRecorder, WorkflowRunStatus
from app.schemas import Draft, Question, QuestionSlot, StoryCard

OutputModel = TypeVar("OutputModel", bound=BaseModel)


class DifyAgentGateway:
    def __init__(
        self,
        client: DifyClient,
        recorder: WorkflowRunRecorder,
        *,
        workflow_version: str = AGENT_WORKFLOW_VERSION,
    ) -> None:
        self._client = client
        self._recorder = recorder
        self._workflow_version = workflow_version

    async def opening_question(self, *, conversation_id: str) -> Question:
        # The opening prompt is a deterministic product rule. Keeping it local also avoids
        # creating a workflow_run that references a conversation before that row exists.
        del conversation_id
        return Question(
            slot=QuestionSlot.EVENT,
            text="请讲一段您想记录的经历。",
        )

    async def follow_up_question(
        self,
        follow_up_index: int,
        *,
        answers: list[str],
        conversation_id: str,
    ) -> Question:
        data = await self._execute(
            task=WorkflowTask.COMPOSE_QUESTION,
            conversation_id=conversation_id,
            inputs={
                "answers_json": json.dumps(answers, ensure_ascii=False),
                "follow_up_index": follow_up_index,
            },
            output_model=ComposeQuestionData,
        )
        return data.question

    async def organize_story(
        self, answers: list[str], *, conversation_id: str
    ) -> StoryCard:
        data = await self._execute(
            task=WorkflowTask.ANALYZE_TURN,
            conversation_id=conversation_id,
            inputs={"answers_json": json.dumps(answers, ensure_ascii=False)},
            output_model=AnalyzeTurnData,
        )
        return data.facts

    async def write_draft(
        self, story_card: StoryCard, *, conversation_id: str
    ) -> Draft:
        story_card_json = story_card.model_dump_json()
        written = await self._execute(
            task=WorkflowTask.WRITE_DRAFT,
            conversation_id=conversation_id,
            inputs={"story_card_json": story_card_json, "style": "concise_social_post"},
            output_model=WriteDraftData,
        )
        verified = await self._execute(
            task=WorkflowTask.VERIFY_DRAFT,
            conversation_id=conversation_id,
            inputs={"story_card_json": story_card_json, "draft": written.content},
            output_model=VerifyDraftData,
        )
        return Draft(content=written.content, verification=verified)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _execute(
        self,
        *,
        task: WorkflowTask,
        conversation_id: str,
        inputs: dict[str, object],
        output_model: type[OutputModel],
    ) -> OutputModel:
        run_id = f"wr_{uuid4().hex}"
        await self._recorder.start(
            run_id=run_id,
            conversation_id=conversation_id,
            task=task,
            input_summary=self._input_summary(inputs),
            workflow_version=self._workflow_version,
        )
        started = monotonic()
        try:
            raw_output = await self._client.run(
                task=task,
                inputs={**inputs, "schema_version": self._workflow_version},
                user=conversation_id,
            )
            envelope = AgentOutputEnvelope.model_validate(raw_output)
            if envelope.task is not task:
                raise DifyOutputError("task_mismatch", "Dify returned the wrong task output")
            if not envelope.ok:
                code = envelope.error.code if envelope.error is not None else "workflow_error"
                message = envelope.error.message if envelope.error is not None else "Workflow failed"
                raise DifyOutputError(code, message)
            data = output_model.model_validate(envelope.data)
        except ValidationError as exc:
            error = DifyOutputError("output_invalid", "Dify output failed schema validation")
            await self._finish(run_id, started, WorkflowRunStatus.FAILED, error.code)
            raise error from exc
        except AgentGatewayError as exc:
            await self._finish(run_id, started, WorkflowRunStatus.FAILED, exc.code)
            raise

        await self._finish(run_id, started, WorkflowRunStatus.SUCCEEDED, None)
        return data

    async def _finish(
        self,
        run_id: str,
        started: float,
        status: WorkflowRunStatus,
        error_code: str | None,
    ) -> None:
        await self._recorder.finish(
            run_id=run_id,
            status=status,
            duration_ms=max(0, round((monotonic() - started) * 1000)),
            error_code=error_code,
        )

    @staticmethod
    def _input_summary(inputs: dict[str, object]) -> str:
        sizes: dict[str, int | None] = {}
        for key, value in inputs.items():
            if isinstance(value, (str, list, dict)):
                sizes[key] = len(value)
            else:
                sizes[key] = None
        return json.dumps(
            {"input_keys": sorted(inputs), "sizes": sizes},
            ensure_ascii=False,
            sort_keys=True,
        )
