from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
from pydantic import ValidationError

from app.agent.contracts import DifyBlockingResponse, WorkflowTask
from app.agent.errors import DifyOutputError, DifyRequestError
from app.agent.usage import CallUsage, identifier, logger


class DifyClient:
    """Minimal async client for published Dify Workflow applications."""

    def __init__(
        self,
        *,
        base_url: str,
        api_keys: dict[WorkflowTask, str],
        timeout_seconds: float,
        max_retries: int,
        retry_backoff_seconds: float,
        http_client: httpx.AsyncClient | None = None,
        unified_tasks: frozenset[WorkflowTask] = frozenset(),
    ) -> None:
        self._unified_tasks = unified_tasks
        self._api_keys = api_keys
        self._max_retries = max_retries
        self._retry_backoff_seconds = retry_backoff_seconds
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(
            base_url=f"{base_url.rstrip('/')}/",
            timeout=httpx.Timeout(timeout_seconds),
        )

    def is_unified(self, task: WorkflowTask) -> bool:
        return task in self._unified_tasks

    async def run(
        self,
        *,
        task: WorkflowTask,
        inputs: dict[str, object],
        user: str,
        usage: CallUsage | None = None,
    ) -> dict[str, Any]:
        api_key = self._api_keys.get(task)
        if not api_key:
            raise DifyRequestError("missing_api_key", f"No API key configured for {task.value}")

        if task in self._unified_tasks:
            inputs = self._unified_inputs(task, inputs)
        elif "user_preferences_json" in inputs:
            # Legacy single-task apps do not declare a preferences variable.
            inputs = {k: v for k, v in inputs.items() if k != "user_preferences_json"}

        for attempt in range(self._max_retries + 1):
            try:
                if usage is not None:
                    usage.attempts += 1
                response = await self._client.post(
                    "workflows/run",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={"inputs": inputs, "response_mode": "blocking", "user": user},
                )
                response.raise_for_status()
                raw = response.json()
                body = DifyBlockingResponse.model_validate(raw)
                if usage is not None:
                    usage.remote_id = body.workflow_run_id or body.data.id
                    usage.workflow_id = body.data.workflow_id
                    usage.remote_seconds = body.data.elapsed_time
                    tokens = raw["data"].get("total_tokens")
                    if type(tokens) is int and tokens >= 0:
                        usage.tokens = tokens
                if body.data.status != "succeeded":
                    logger.warning(
                        "Dify task=%s run=%s status=%s error=%s", task.value,
                        identifier(body.workflow_run_id or body.data.id), identifier(body.data.status),
                        "schema" if "Structured output validation failed" in (body.data.error or "")
                        else "workflow",
                    )
                    # Only salvage an explicit final chat result. The gateway still
                    # validates task, envelope, business fields and model proxy use.
                    if (
                        body.data.status == "partial-succeeded"
                        and task in (WorkflowTask.ANALYZE_TURN, WorkflowTask.COMPOSE_QUESTION)
                        and body.data.outputs and body.data.outputs.get("result")
                    ):
                        output = self._extract_output(body.data.outputs)
                        if output.get("ok") is True and output.get("task") == task.value:
                            return output
                    raise DifyRequestError(
                        "workflow_failed", body.data.error or "Dify workflow failed"
                    )
                return self._extract_output(body.data.outputs)
            except httpx.TimeoutException as exc:
                error = DifyRequestError("timeout", "Dify workflow timed out")
                if not await self._retry(attempt):
                    raise error from exc
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code
                error = DifyRequestError(f"http_{status}", "Dify workflow request failed")
                if status not in {429, 500, 502, 503, 504} or not await self._retry(attempt):
                    raise error from exc
            except httpx.RequestError as exc:
                error = DifyRequestError("transport_error", "Could not reach Dify")
                if not await self._retry(attempt):
                    raise error from exc
            except (ValidationError, ValueError, TypeError) as exc:
                error = DifyRequestError("invalid_response", "Dify returned an invalid response")
                if not await self._retry(attempt):
                    raise error from exc

        raise AssertionError("retry loop exited unexpectedly")

    @staticmethod
    def _unified_inputs(task: WorkflowTask, inputs: dict[str, object]) -> dict[str, str]:
        # The gateway serializes individual fields for the legacy per-task apps.
        # Credentials must never become part of the prompt or story history.
        tokens = {k: v for k, v in inputs.items() if k.startswith("model_proxy_token")}
        payload = {}
        for name, value in inputs.items():
            if name == "schema_version" or name in tokens:
                continue
            if name.endswith("_json") and isinstance(value, str):
                payload[name.removesuffix("_json")] = json.loads(value)
            else:
                payload[name] = value
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        if len(encoded) > 24000 and isinstance(payload.get("conversation_history"), list):
            # Keep the newest messages and the complete current card. Never truncate a turn.
            history = payload["conversation_history"]
            while len(encoded) > 24000 and len(history) > 2:
                excess = len(encoded) - 24000
                start = 0
                while excess > 0 and start < len(history) - 2:
                    excess -= len(json.dumps(history[start], ensure_ascii=False, separators=(",", ":"))) + 1
                    start += 1
                del history[:start]
                encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        if len(encoded) > 24000:
            raise DifyRequestError("payload_too_long", "Dify payload exceeds 24000 characters")
        return {
            "task": task.value,
            "schema_version": str(inputs["schema_version"]),
            "payload_json": encoded,
            **tokens,
        }

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def _retry(self, attempt: int) -> bool:
        if attempt >= self._max_retries:
            return False
        delay = self._retry_backoff_seconds * (2**attempt)
        if delay > 0:
            await asyncio.sleep(delay)
        return True

    @staticmethod
    def _extract_output(outputs: dict[str, Any]) -> dict[str, Any]:
        candidate: object = outputs.get("result", outputs)
        if isinstance(candidate, str):
            try:
                candidate = json.loads(candidate)
            except json.JSONDecodeError as exc:
                raise DifyOutputError(
                    "output_not_json", "Dify result must be a JSON object"
                ) from exc
        if not isinstance(candidate, dict):
            raise DifyOutputError("output_not_object", "Dify result must be a JSON object")
        return candidate
