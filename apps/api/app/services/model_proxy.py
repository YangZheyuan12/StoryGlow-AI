from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
from collections.abc import Callable
from dataclasses import dataclass
from time import monotonic, time
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from app.agent.contracts import WorkflowTask
from app.schemas import (
    ErrorCode,
    ModelProxyRequest,
    ModelProxyResponse,
    ModelProxyUsage,
)
from app.services.entities import ModelRun
from app.services.errors import DomainError
from app.services.model_configs import (
    SYSTEM_MODEL_CONFIG_ID,
    ModelConfigService,
    RuntimeModelConfig,
)
from app.services.model_runs import ModelRunRepository


@dataclass(frozen=True)
class ModelRunClaims:
    model_run_id: str
    user_id: str
    conversation_id: str
    workflow_run_id: str
    task: WorkflowTask
    model_config_id: str
    issued_at: int
    expires_at: int
    stage: str = ""


class ModelRunTokenCodec:
    def __init__(
        self,
        signing_key: str,
        *,
        ttl_seconds: int = 600,
        clock: Callable[[], float] = time,
    ) -> None:
        self._key = signing_key.encode() if signing_key else None
        self._ttl_seconds = ttl_seconds
        self._clock = clock

    def issue(
        self,
        *,
        user_id: str,
        conversation_id: str,
        workflow_run_id: str,
        task: WorkflowTask,
        model_config_id: str,
        stage: str = "",
    ) -> str:
        if self._key is None:
            raise RuntimeError("MODEL_PROXY_SIGNING_KEY is not configured")
        issued_at = int(self._clock())
        payload = {
            "jti": f"mr_{uuid4().hex}",
            "uid": user_id,
            "cid": conversation_id,
            "wid": workflow_run_id,
            "task": task.value,
            "mid": model_config_id,
            "stage": stage,
            "iat": issued_at,
            "exp": issued_at + self._ttl_seconds,
        }
        encoded = self._encode(json.dumps(payload, separators=(",", ":")).encode())
        signature = self._encode(hmac.new(self._key, encoded.encode(), hashlib.sha256).digest())
        return f"v1.{encoded}.{signature}"

    def decode(self, token: str | None) -> ModelRunClaims:
        if self._key is None:
            raise DomainError(
                code=ErrorCode.MODEL_CONFIG_UNAVAILABLE,
                message="服务器尚未配置模型代理签名密钥。",
                status_code=503,
            )
        try:
            version, encoded, signature = (token or "").split(".")
            expected = self._encode(
                hmac.new(self._key, encoded.encode(), hashlib.sha256).digest()
            )
            if version != "v1" or not hmac.compare_digest(signature, expected):
                raise ValueError("signature mismatch")
            payload = json.loads(self._decode(encoded))
            claims = ModelRunClaims(
                model_run_id=str(payload["jti"]),
                user_id=str(payload["uid"]),
                conversation_id=str(payload["cid"]),
                workflow_run_id=str(payload["wid"]),
                task=WorkflowTask(payload["task"]),
                model_config_id=str(payload["mid"]),
                stage=payload.get("stage", ""),
                issued_at=int(payload["iat"]),
                expires_at=int(payload["exp"]),
            )
            now = int(self._clock())
            if claims.expires_at < now or claims.issued_at > now + 30:
                raise ValueError("token expired or not yet valid")
            if not all(
                (
                    claims.model_run_id.startswith("mr_"),
                    claims.user_id,
                    claims.conversation_id,
                    claims.workflow_run_id.startswith("wr_"),
                    claims.model_config_id.startswith("mc_"),
                )
            ):
                raise ValueError("invalid claims")
            return claims
        except (
            binascii.Error,
            KeyError,
            TypeError,
            UnicodeDecodeError,
            ValueError,
            json.JSONDecodeError,
        ) as exc:
            raise DomainError(
                code=ErrorCode.MODEL_PROXY_TOKEN_INVALID,
                message="模型代理运行凭证无效或已过期。",
                status_code=401,
            ) from exc

    @staticmethod
    def _encode(value: bytes) -> str:
        return base64.urlsafe_b64encode(value).rstrip(b"=").decode()

    @staticmethod
    def _decode(value: str) -> bytes:
        return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


class _ProviderMessage(BaseModel):
    model_config = ConfigDict(extra="ignore")

    content: str


class _ProviderChoice(BaseModel):
    model_config = ConfigDict(extra="ignore")

    message: _ProviderMessage
    finish_reason: str | None = None


class _ProviderUsage(BaseModel):
    model_config = ConfigDict(extra="ignore")

    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None


class _ProviderResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str | None = None
    choices: list[_ProviderChoice]
    usage: _ProviderUsage | None = None


class ModelProxyService:
    def __init__(
        self,
        model_configs: ModelConfigService,
        runs: ModelRunRepository,
        token_codec: ModelRunTokenCodec,
        *,
        http_client: httpx.AsyncClient | None = None,
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if http_client is not None and http_transport is not None:
            raise ValueError("http_client and http_transport cannot both be supplied")
        self._model_configs = model_configs
        self._runs = runs
        self._token_codec = token_codec
        self._owns_client = http_client is None
        self._http_client = http_client or httpx.AsyncClient(transport=http_transport)

    async def run(self, token: str | None, request: ModelProxyRequest) -> ModelProxyResponse:
        claims = self._token_codec.decode(token)
        existing = await self._runs.get(claims.model_run_id)
        if existing is not None:
            if existing.status == "succeeded" and existing.response_payload is not None:
                return ModelProxyResponse.model_validate(existing.response_payload)
            raise self._duplicate(claims.model_run_id)

        runtime = await self._model_configs.resolve_runtime(
            claims.user_id, claims.model_config_id
        )
        run = ModelRun(
            model_run_id=claims.model_run_id,
            user_id=claims.user_id,
            conversation_id=claims.conversation_id,
            # The DB allows one primary call per workflow. Auxiliary calls use
            # their own signed ids, retaining the parent in the request metadata.
            workflow_run_id=None if claims.stage else claims.workflow_run_id,
            request_id=claims.workflow_run_id if claims.stage else None,
            task=claims.task.value,
            # The shared server model is not a user_model_configs row, so keep the
            # nullable audit FK empty while retaining model_name and token usage.
            model_config_id=(
                None
                if claims.model_config_id == SYSTEM_MODEL_CONFIG_ID
                else claims.model_config_id
            ),
            model_name=runtime.model_name,
            status="running",
            request_payload={**request.model_dump(mode="json"),
                             **({"stage": claims.stage} if claims.stage else {})},
        )
        if not await self._runs.create(run):
            raise self._duplicate(claims.model_run_id)

        started = monotonic()
        try:
            provider_payload = self._provider_payload(runtime, request, claims.task)
            response = await self._http_client.post(
                self._chat_completions_url(runtime.base_url),
                headers={"Authorization": f"Bearer {runtime.api_key}"},
                json=provider_payload,
                timeout=httpx.Timeout(runtime.timeout_seconds),
            )
            if self._temperature_rejected(response, provider_payload):
                provider_payload.pop("temperature", None)
                response = await self._http_client.post(
                    self._chat_completions_url(runtime.base_url),
                    headers={"Authorization": f"Bearer {runtime.api_key}"},
                    json=provider_payload,
                    timeout=httpx.Timeout(runtime.timeout_seconds),
                )
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            await self._fail(
                claims.model_run_id,
                started,
                error_code=f"provider_http_{status}",
                response_payload=self._error_payload(exc.response),
            )
            raise DomainError(
                code=ErrorCode.MODEL_PROVIDER_ERROR,
                message="模型服务拒绝了本次请求，请检查模型配置或稍后重试。",
                status_code=502,
                retryable=status == 429 or status >= 500,
                details={"provider_status": status},
            ) from exc
        except (httpx.TimeoutException, httpx.NetworkError, httpx.RequestError) as exc:
            error_code = "provider_timeout" if isinstance(exc, httpx.TimeoutException) else "provider_network"
            await self._fail(claims.model_run_id, started, error_code=error_code)
            raise DomainError(
                code=ErrorCode.MODEL_PROVIDER_ERROR,
                message="暂时无法连接模型服务，请稍后重试。",
                status_code=502,
                retryable=True,
            ) from exc

        try:
            provider = _ProviderResponse.model_validate(response.json())
            choice = provider.choices[0]
            content = choice.message.content.strip()
            if not content:
                raise ValueError("empty model content")
            if runtime.json_mode:
                structured = json.loads(content)
                if not isinstance(structured, dict):
                    raise ValueError("JSON model output must be an object")
                content = json.dumps(structured, ensure_ascii=False, separators=(",", ":"))
            usage = self._usage(provider.usage)
            provider_request_id = provider.id or response.headers.get("x-request-id")
            result = ModelProxyResponse(
                content=content,
                model_name=runtime.model_name,
                provider_request_id=provider_request_id,
                finish_reason=choice.finish_reason,
                usage=usage,
            )
        except (ValidationError, ValueError, IndexError, json.JSONDecodeError) as exc:
            await self._fail(
                claims.model_run_id,
                started,
                error_code="provider_response_invalid",
                response_payload=self._error_payload(response),
            )
            raise DomainError(
                code=ErrorCode.MODEL_PROVIDER_RESPONSE_INVALID,
                message="模型服务返回了无法识别的结果。",
                status_code=502,
            ) from exc

        await self._runs.finish(
            claims.model_run_id,
            status="succeeded",
            prompt_tokens=usage.prompt_tokens,
            completion_tokens=usage.completion_tokens,
            total_tokens=usage.total_tokens,
            duration_ms=self._duration_ms(started),
            error_code=None,
            provider_request_id=provider_request_id,
            response_payload=result.model_dump(mode="json"),
        )
        return result

    async def aclose(self) -> None:
        if self._owns_client:
            await self._http_client.aclose()

    async def _fail(
        self,
        model_run_id: str,
        started: float,
        *,
        error_code: str,
        response_payload: dict[str, object] | None = None,
    ) -> None:
        await self._runs.finish(
            model_run_id,
            status="failed",
            prompt_tokens=None,
            completion_tokens=None,
            total_tokens=None,
            duration_ms=self._duration_ms(started),
            error_code=error_code,
            provider_request_id=None,
            response_payload=response_payload,
        )

    @staticmethod
    def _provider_payload(
        runtime: RuntimeModelConfig,
        request: ModelProxyRequest,
        task: WorkflowTask,
    ) -> dict[str, object]:
        payload: dict[str, object] = {
            "model": runtime.model_name,
            "messages": [message.model_dump(mode="json") for message in request.messages],
        }
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.max_tokens is not None:
            payload["max_tokens"] = request.max_tokens
        if runtime.json_mode:
            payload["response_format"] = {"type": "json_object"}
        if ModelProxyService._is_official_deepseek(runtime.base_url):
            if task in {
                WorkflowTask.ANALYZE_TURN,
                WorkflowTask.COMPOSE_QUESTION,
                WorkflowTask.WRITE_DRAFT,
            }:
                payload["thinking"] = {"type": "disabled"}
            else:
                payload["reasoning_effort"] = "low"
        return payload

    @staticmethod
    def _is_official_deepseek(base_url: str) -> bool:
        hostname = (urlparse(base_url).hostname or "").lower()
        return hostname == "api.deepseek.com"

    @staticmethod
    def _temperature_rejected(
        response: httpx.Response, payload: dict[str, object]
    ) -> bool:
        return (
            response.status_code == 400
            and "temperature" in payload
            and "temperature" in response.text.lower()
        )

    @staticmethod
    def _usage(value: _ProviderUsage | None) -> ModelProxyUsage:
        if value is None:
            return ModelProxyUsage()
        prompt = ModelProxyService._token(value.prompt_tokens)
        completion = ModelProxyService._token(value.completion_tokens)
        total = ModelProxyService._token(value.total_tokens)
        if total is None and prompt is not None and completion is not None:
            total = prompt + completion
        return ModelProxyUsage(
            prompt_tokens=prompt,
            completion_tokens=completion,
            total_tokens=total,
        )

    @staticmethod
    def _token(value: object) -> int | None:
        return value if type(value) is int and value >= 0 else None

    @staticmethod
    def _duration_ms(started: float) -> int:
        return max(0, round((monotonic() - started) * 1000))

    @staticmethod
    def _chat_completions_url(base_url: str) -> str:
        return base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"

    @staticmethod
    def _error_payload(response: httpx.Response) -> dict[str, object]:
        try:
            body: Any = response.json()
        except (json.JSONDecodeError, ValueError):
            body = None
        return {"status_code": response.status_code, "body": body}

    @staticmethod
    def _duplicate(model_run_id: str) -> DomainError:
        return DomainError(
            code=ErrorCode.MODEL_PROXY_DUPLICATE,
            message="这个模型运行请求正在处理或已经失败，请勿重复提交。",
            status_code=409,
            details={"model_run_id": model_run_id},
        )
