from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from time import monotonic
from typing import Protocol, TypeVar
from uuid import uuid4

from pydantic import BaseModel, ValidationError

from app.agent.contracts import (
    AGENT_WORKFLOW_VERSION,
    Acknowledgement,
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
from app.agent.usage import CallUsage, UsageLog, logger
from app.schemas import Draft, Question, QuestionSlot, StoryCard, UserProfile

OutputModel = TypeVar("OutputModel", bound=BaseModel)


class ModelRunTokenIssuer(Protocol):
    def issue(
        self,
        *,
        user_id: str,
        conversation_id: str,
        workflow_run_id: str,
        task: WorkflowTask,
        model_config_id: str,
        stage: str = "",
    ) -> str: ...


class DifyAgentGateway:
    def __init__(
        self,
        client: DifyClient,
        recorder: WorkflowRunRecorder,
        *,
        workflow_version: str = AGENT_WORKFLOW_VERSION,
        model_run_token_issuer: ModelRunTokenIssuer | None = None,
        proxy_succeeded: Callable[[str], Awaitable[bool]] | None = None,
    ) -> None:
        self._proxy_succeeded = proxy_succeeded
        self._usage = UsageLog()
        self._client = client
        self._recorder = recorder
        self._workflow_version = workflow_version
        self._model_run_token_issuer = model_run_token_issuer

    async def opening_question(
        self, *, conversation_id: str, profile: UserProfile | None = None
    ) -> Question:
        # The opening prompt is a deterministic product rule. Keeping it local also avoids
        # creating a workflow_run that references a conversation before that row exists.
        del conversation_id
        text = "您好，今天想跟我聊点什么？最近的一件小事，或是一直记在心里的往事，都可以慢慢讲。"
        if profile and profile.hobbies:
            text = f"您好，今天想聊聊“{profile.hobbies[0]}”吗？也可以聊点别的，您慢慢讲。"
        return Question(
            slot=QuestionSlot.EVENT,
            text=text,
        )

    async def analyze_turn(
        self,
        answers: list[str],
        *,
        answer_slots: list[str],
        conversation_id: str,
        profile: UserProfile | None = None,
        context: dict[str, object] | None = None,
    ) -> AnalyzeTurnData:
        context_inputs = dict(context or {})
        context_inputs.setdefault(
            "conversation_history_json",
            json.dumps(
                [{"role": "user", "content": answer} for answer in answers],
                ensure_ascii=False,
            ),
        )
        context_inputs.setdefault("intent", "turn")
        return await self._execute(
            task=WorkflowTask.ANALYZE_TURN,
            conversation_id=conversation_id,
            inputs={
                **context_inputs,
                "answers_json": json.dumps(answers, ensure_ascii=False),
                "answer_slots_json": json.dumps(answer_slots, ensure_ascii=False),
                "profile_json": profile.model_dump_json(by_alias=True) if profile else "null",
            },
            output_model=AnalyzeTurnData,
        )

    async def follow_up_question(
        self,
        follow_up_index: int,
        *,
        answers: list[str],
        answer_slots: list[str],
        analysis: AnalyzeTurnData,
        context: dict[str, object] | None = None,
        conversation_id: str,
        profile: UserProfile | None = None,
    ) -> Question | Acknowledgement:
        data = await self._execute(
            task=WorkflowTask.COMPOSE_QUESTION,
            conversation_id=conversation_id,
            inputs={
                **(context or {}),
                "answers_json": json.dumps(answers, ensure_ascii=False),
                "answer_slots_json": json.dumps(answer_slots, ensure_ascii=False),
                # Dify's text-input variables reject JSON numbers with HTTP 400.
                "follow_up_index": str(follow_up_index),
                "facts_json": analysis.facts.model_dump_json(),
                "missing_slots_json": json.dumps(
                    [slot.value for slot in analysis.missing_slots],
                    ensure_ascii=False,
                ),
                "profile_json": profile.model_dump_json(by_alias=True) if profile else "null",
            },
            output_model=ComposeQuestionData,
        )
        return data.question

    async def organize_story(self, answers: list[str], *, conversation_id: str) -> StoryCard:
        fallback_slots = [
            QuestionSlot.EVENT,
            QuestionSlot.ACTION,
            QuestionSlot.RESULT,
            QuestionSlot.FEELING,
        ][: len(answers)]
        data = await self.analyze_turn(
            answers,
            answer_slots=[slot.value for slot in fallback_slots],
            profile=None,
            conversation_id=conversation_id,
            context={"intent": "organize"},
        )
        return data.facts

    async def write_draft(
        self,
        story_card: StoryCard,
        *,
        conversation_id: str,
        context: dict[str, object] | None = None,
    ) -> Draft:
        story_card_json = story_card.model_dump_json()
        context_inputs = dict(context or {})
        target_min = int(context_inputs.pop("__draft_target_min", 500))
        target_max = int(context_inputs.pop("__draft_target_max", 800))
        style = f"warm_natural_story_{target_min}_to_{target_max}_chars"
        if "user_preferences_json" in context_inputs and self._client.is_unified(WorkflowTask.WRITE_DRAFT):
            prefs = json.loads(str(context_inputs["user_preferences_json"]))
            style = f"{prefs['style']}，{prefs['length']}。以用户本轮明确要求为准。"
        written = await self._execute(
            task=WorkflowTask.WRITE_DRAFT,
            conversation_id=conversation_id,
            inputs={
                **context_inputs,
                "story_card_json": story_card_json,
                "style": style[:80],
            },
            output_model=WriteDraftData,
        )
        return await self.verify_draft(
            story_card, written.content, conversation_id=conversation_id, context=context
        )

    async def verify_draft(
        self,
        story_card: StoryCard,
        content: str,
        *,
        conversation_id: str,
        context: dict[str, object] | None = None,
    ) -> Draft:
        story_card_json = story_card.model_dump_json()
        context_inputs = dict(context or {})
        context_inputs.pop("__draft_target_min", None)
        context_inputs.pop("__draft_target_max", None)
        context_inputs.pop("user_preferences_json", None)
        verified = await self._execute(
            task=WorkflowTask.VERIFY_DRAFT,
            conversation_id=conversation_id,
            inputs={
                **context_inputs,
                "story_card_json": story_card_json,
                "draft": content,
            },
            output_model=VerifyDraftData,
        )
        return Draft(content=content, verification=verified)

    def story_completed(self, conversation_id: str) -> None:
        self._usage.summary(conversation_id, completed=True)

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
        model_user_id = inputs.pop("__model_user_id", None)
        model_config_id = inputs.pop("__model_config_id", None)
        if model_config_id and self._model_run_token_issuer is None:
            raise DifyOutputError("proxy_disabled", "Custom model proxy is disabled")
        if (
            self._model_run_token_issuer is not None
            and isinstance(model_user_id, str)
            and isinstance(model_config_id, str)
        ):
            inputs["model_proxy_token"] = self._model_run_token_issuer.issue(
                user_id=model_user_id,
                conversation_id=conversation_id,
                workflow_run_id=run_id,
                task=task,
                model_config_id=model_config_id,
            )
            if task == WorkflowTask.WRITE_DRAFT and self._client.is_unified(task):
                for stage in ("firstreview", "revisionwriter", "secondreview"):
                    inputs[f"model_proxy_token_{stage}"] = self._model_run_token_issuer.issue(
                        user_id=model_user_id, conversation_id=conversation_id,
                        workflow_run_id=run_id, task=task, model_config_id=model_config_id,
                        stage=stage,
                    )
        await self._recorder.start(
            run_id=run_id,
            conversation_id=conversation_id,
            task=task,
            input_summary=self._input_summary(inputs),
            workflow_version=self._workflow_version,
        )
        usage = CallUsage()
        status = "interrupted"
        ready = verification = None
        started = monotonic()
        try:
            raw_output = await self._client.run(
                task=task,
                inputs={**inputs, "schema_version": self._workflow_version},
                user=conversation_id,
                usage=usage,
            )
            if task is WorkflowTask.ANALYZE_TURN:
                self._fill_missing_story_title(raw_output)
            token = inputs.get("model_proxy_token")
            if (
                isinstance(token, str)
                and self._proxy_succeeded
                and not await self._proxy_succeeded(token)
            ):
                raise DifyOutputError("proxy_unused", "Workflow did not use selected model")
            if raw_output.get("ok") is True:
                raw_output.setdefault("error", None)
            envelope = AgentOutputEnvelope.model_validate(raw_output)
            if envelope.task is not task:
                raise DifyOutputError("task_mismatch", "Dify returned the wrong task output")
            if not envelope.ok:
                code = envelope.error.code if envelope.error is not None else "workflow_error"
                message = (
                    envelope.error.message if envelope.error is not None else "Workflow failed"
                )
                raise DifyOutputError(code, message)
            data = output_model.model_validate(envelope.data)
            status = "succeeded"
            if isinstance(data, AnalyzeTurnData):
                ready = data.ready_to_generate
            if isinstance(data, VerifyDraftData):
                verification = data.status.value
        except ValidationError as exc:
            status = "output_invalid"
            validation_errors = [
                {
                    "loc": ".".join(str(part) for part in item["loc"]),
                    "type": item["type"],
                }
                for item in exc.errors(include_url=False, include_input=False)
            ]
            logger.warning(
                "Dify output validation failed task=%s errors=%s",
                task.value,
                validation_errors,
            )
            error = DifyOutputError("output_invalid", "Dify output failed schema validation")
            await self._finish(run_id, started, WorkflowRunStatus.FAILED, error.code)
            raise error from exc
        except AgentGatewayError as exc:
            # Envelope error codes may contain model-generated free text.
            status = "output_error" if isinstance(exc, DifyOutputError) else exc.code
            await self._finish(run_id, started, WorkflowRunStatus.FAILED, exc.code)
            raise
        finally:
            self._usage.record(
                conversation_id,
                task,
                inputs.get("intent"),
                usage,
                monotonic() - started,
                status,
                ready,
                verification,
            )

        await self._finish(run_id, started, WorkflowRunStatus.SUCCEEDED, None)
        return data

    @staticmethod
    def _fill_missing_story_title(raw_output: dict[str, object]) -> None:
        """Keep an otherwise valid analysis when a model returns a null title."""
        data = raw_output.get("data")
        if not isinstance(data, dict):
            return
        facts = data.get("facts")
        if not isinstance(facts, dict):
            return
        title = facts.get("title")
        if isinstance(title, str) and title.strip():
            facts["title"] = title.strip()
            return
        event = facts.get("event")
        if isinstance(event, str):
            fallback = " ".join(event.split()).strip(" ，,。！？!?；;")
        else:
            fallback = ""
        facts["title"] = fallback[:40] or "待整理的故事"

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
