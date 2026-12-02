from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
from pydantic import ValidationError

from app.agent.contracts import DifyBlockingResponse, WorkflowTask
from app.agent.errors import DifyOutputError, DifyRequestError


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
    ) -> None:
        self._api_keys = api_keys
        self._max_retries = max_retries
        self._retry_backoff_seconds = retry_backoff_seconds
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(
            base_url=f"{base_url.rstrip('/')}/",
            timeout=httpx.Timeout(timeout_seconds),
        )

    async def run(
        self,
        *,
        task: WorkflowTask,
        inputs: dict[str, object],
        user: str,
    ) -> dict[str, Any]:
        api_key = self._api_keys.get(task)
        if not api_key:
            raise DifyRequestError("missing_api_key", f"No API key configured for {task.value}")

        for attempt in range(self._max_retries + 1):
            try:
                response = await self._client.post(
                    "workflows/run",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={"inputs": inputs, "response_mode": "blocking", "user": user},
                )
                response.raise_for_status()
                body = DifyBlockingResponse.model_validate(response.json())
                if body.data.status != "succeeded":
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
