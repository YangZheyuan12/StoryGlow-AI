from __future__ import annotations

import asyncio
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from time import monotonic
from typing import Protocol
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet, InvalidToken

from app.schemas import ErrorCode
from app.schemas.model_config import (
    ModelConfigListResponse,
    ModelConfigOut,
    ModelConnectionTestResponse,
)
from app.services.entities import User, UserModelConfig
from app.services.errors import DomainError

SYSTEM_MODEL_CONFIG_ID = "mc_system"


@dataclass(frozen=True)
class RuntimeModelConfig:
    model_config_id: str
    base_url: str
    api_key: str
    model_name: str
    json_mode: bool
    timeout_seconds: int


class ModelConfigRepository(Protocol):
    async def list_for_user(self, user_id: str) -> list[UserModelConfig]: ...

    async def get(self, user_id: str, model_config_id: str) -> UserModelConfig | None: ...

    async def create(self, config: UserModelConfig) -> bool: ...

    async def update(self, config: UserModelConfig) -> bool: ...

    async def delete(self, user_id: str, model_config_id: str) -> bool: ...

    async def set_default(self, user_id: str, model_config_id: str) -> UserModelConfig | None: ...


class InMemoryModelConfigRepository:
    def __init__(self) -> None:
        self._configs: dict[str, UserModelConfig] = {}
        self._lock = asyncio.Lock()

    async def list_for_user(self, user_id: str) -> list[UserModelConfig]:
        async with self._lock:
            items = [item for item in self._configs.values() if item.user_id == user_id]
            items.sort(key=lambda item: (not item.is_default, item.created_at, item.model_config_id))
            return deepcopy(items)

    async def get(self, user_id: str, model_config_id: str) -> UserModelConfig | None:
        async with self._lock:
            item = self._configs.get(model_config_id)
            return deepcopy(item) if item is not None and item.user_id == user_id else None

    async def create(self, config: UserModelConfig) -> bool:
        async with self._lock:
            if self._name_exists(config):
                return False
            if config.is_default:
                self._clear_default(config.user_id)
            self._configs[config.model_config_id] = deepcopy(config)
            return True

    async def update(self, config: UserModelConfig) -> bool:
        async with self._lock:
            current = self._configs.get(config.model_config_id)
            if current is None or current.user_id != config.user_id or self._name_exists(config):
                return False
            if config.is_default:
                self._clear_default(config.user_id)
            self._configs[config.model_config_id] = deepcopy(config)
            return True

    async def delete(self, user_id: str, model_config_id: str) -> bool:
        async with self._lock:
            item = self._configs.get(model_config_id)
            if item is None or item.user_id != user_id:
                return False
            del self._configs[model_config_id]
            return True

    async def set_default(self, user_id: str, model_config_id: str) -> UserModelConfig | None:
        async with self._lock:
            item = self._configs.get(model_config_id)
            if item is None or item.user_id != user_id:
                return None
            self._clear_default(user_id)
            item = replace(item, is_default=True, updated_at=datetime.now(UTC))
            self._configs[model_config_id] = item
            return deepcopy(item)

    def _name_exists(self, config: UserModelConfig) -> bool:
        return any(
            item.user_id == config.user_id
            and item.model_config_id != config.model_config_id
            and item.display_name == config.display_name
            for item in self._configs.values()
        )

    def _clear_default(self, user_id: str) -> None:
        for config_id, item in list(self._configs.items()):
            if item.user_id == user_id and item.is_default:
                self._configs[config_id] = replace(item, is_default=False)


class ApiKeyCipher:
    def __init__(self, key: str) -> None:
        try:
            self._fernet = Fernet(key.encode()) if key else None
        except (TypeError, ValueError) as exc:
            raise RuntimeError("MODEL_CONFIG_ENCRYPTION_KEY is not a valid Fernet key") from exc

    def encrypt(self, value: str) -> str:
        if self._fernet is None:
            raise RuntimeError("MODEL_CONFIG_ENCRYPTION_KEY is not configured")
        return self._fernet.encrypt(value.encode()).decode()

    def decrypt(self, value: str) -> str:
        if self._fernet is None:
            raise RuntimeError("MODEL_CONFIG_ENCRYPTION_KEY is not configured")
        try:
            return self._fernet.decrypt(value.encode()).decode()
        except InvalidToken as exc:
            raise RuntimeError("Stored model API key cannot be decrypted") from exc


class ModelConfigService:
    def __init__(
        self,
        repository: ModelConfigRepository,
        *,
        encryption_key: str,
        allowed_urls: frozenset[str] | None = None,
        server_runtime: RuntimeModelConfig | None = None,
        user_models_enabled: bool = True,
        http_client: httpx.AsyncClient | None = None,
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if http_client is not None and http_transport is not None:
            raise ValueError("http_client and http_transport cannot both be supplied")
        self._repository = repository
        self._allowed_urls = allowed_urls
        self._server_runtime = server_runtime
        self._user_models_enabled = user_models_enabled
        self._cipher = ApiKeyCipher(encryption_key)
        self._owns_client = http_client is None
        self._http_client = http_client or httpx.AsyncClient(transport=http_transport)

    def _check_url(self, url: str) -> None:
        if self._allowed_urls is not None and url.rstrip("/") not in self._allowed_urls:
            raise DomainError(code=ErrorCode.ACTION_NOT_ALLOWED, status_code=403,
                              message="该模型地址未获服务器允许，请联系管理员配置。")

    async def list(self, user: User) -> ModelConfigListResponse:
        if not self._user_models_enabled or self._server_runtime is not None:
            return ModelConfigListResponse(items=[])
        items = await self._repository.list_for_user(user.user_id)
        return ModelConfigListResponse(items=[self._out(item) for item in items])

    async def create(
        self,
        user: User,
        *,
        display_name: str,
        base_url: str,
        api_key: str,
        model_name: str,
        json_mode: bool,
        timeout_seconds: int,
        is_default: bool,
        enabled: bool,
    ) -> ModelConfigOut:
        self._ensure_user_models_enabled()
        self._check_url(base_url)
        existing = await self._repository.list_for_user(user.user_id)
        config = UserModelConfig(
            model_config_id=f"mc_{uuid4().hex}",
            user_id=user.user_id,
            display_name=display_name,
            base_url=base_url,
            api_key_ciphertext=self._encrypt(api_key),
            api_key_hint=self._key_hint(api_key),
            model_name=model_name,
            json_mode=json_mode,
            timeout_seconds=timeout_seconds,
            is_default=is_default or not existing,
            enabled=enabled,
        )
        if not await self._repository.create(config):
            raise self._conflict()
        return self._out(config)

    async def update(
        self,
        user: User,
        model_config_id: str,
        *,
        display_name: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        model_name: str | None = None,
        json_mode: bool | None = None,
        timeout_seconds: int | None = None,
        is_default: bool | None = None,
        enabled: bool | None = None,
    ) -> ModelConfigOut:
        self._ensure_user_models_enabled()
        current = await self._require(user.user_id, model_config_id)
        self._check_url(base_url or current.base_url)
        if base_url and base_url != current.base_url and not api_key:
            raise DomainError(code=ErrorCode.ACTION_NOT_ALLOWED, status_code=400,
                              message="更换模型接口地址时，请重新输入密钥。")
        updated = replace(
            current,
            display_name=display_name if display_name is not None else current.display_name,
            base_url=base_url if base_url is not None else current.base_url,
            api_key_ciphertext=(self._encrypt(api_key) if api_key is not None else current.api_key_ciphertext),
            api_key_hint=self._key_hint(api_key) if api_key is not None else current.api_key_hint,
            model_name=model_name if model_name is not None else current.model_name,
            json_mode=json_mode if json_mode is not None else current.json_mode,
            timeout_seconds=(
                timeout_seconds if timeout_seconds is not None else current.timeout_seconds
            ),
            is_default=is_default if is_default is not None else current.is_default,
            enabled=enabled if enabled is not None else current.enabled,
            updated_at=datetime.now(UTC),
        )
        if not await self._repository.update(updated):
            raise self._conflict()
        return self._out(updated)

    async def delete(self, user: User, model_config_id: str) -> None:
        self._ensure_user_models_enabled()
        if not await self._repository.delete(user.user_id, model_config_id):
            raise self._not_found(model_config_id)

    async def set_default(self, user: User, model_config_id: str) -> ModelConfigOut:
        self._ensure_user_models_enabled()
        config = await self._repository.set_default(user.user_id, model_config_id)
        if config is None:
            raise self._not_found(model_config_id)
        return self._out(config)

    async def initial_selection(self, user: User, model_config_id: str | None) -> str | None:
        """Resolve an explicit model, or inherit the user's enabled default model."""
        if not self._user_models_enabled or self._server_runtime is not None:
            if model_config_id is not None:
                self._raise_server_managed()
            # Keep the nullable conversation foreign key empty. The shared runtime is
            # injected into every agent call by ConversationService.
            return None
        if model_config_id is not None:
            return await self.validate_selection(user, model_config_id)
        configs = await self._repository.list_for_user(user.user_id)
        default = next((item for item in configs if item.is_default and item.enabled), None)
        return default.model_config_id if default is not None else None

    async def validate_selection(self, user: User, model_config_id: str | None) -> str | None:
        """Ensure a conversation can only select one of its owner's enabled models."""
        if not self._user_models_enabled or self._server_runtime is not None:
            if model_config_id is not None:
                self._raise_server_managed()
            return None
        if model_config_id is None:
            return None
        config = await self._require(user.user_id, model_config_id)
        if not config.enabled:
            raise DomainError(
                code=ErrorCode.ACTION_NOT_ALLOWED,
                message="这个模型配置已停用，请先启用后再选择。",
                status_code=409,
                details={"model_config_id": model_config_id},
            )
        return config.model_config_id

    async def resolve_runtime(
        self, user_id: str, model_config_id: str
    ) -> RuntimeModelConfig:
        if self._server_runtime is not None:
            if model_config_id != self._server_runtime.model_config_id:
                self._raise_server_managed()
            return self._server_runtime
        if not self._user_models_enabled:
            raise self._unavailable()
        config = await self._require(user_id, model_config_id)
        if not config.enabled:
            raise DomainError(
                code=ErrorCode.ACTION_NOT_ALLOWED,
                message="这个模型配置已停用。",
                status_code=409,
                details={"model_config_id": model_config_id},
            )
        self._check_url(config.base_url)
        return RuntimeModelConfig(
            model_config_id=config.model_config_id,
            base_url=config.base_url,
            api_key=self._decrypt(config.api_key_ciphertext),
            model_name=config.model_name,
            json_mode=config.json_mode,
            timeout_seconds=config.timeout_seconds,
        )

    async def test_connection(
        self, user: User, model_config_id: str
    ) -> ModelConnectionTestResponse:
        self._ensure_user_models_enabled()
        config = await self._require(user.user_id, model_config_id)
        self._check_url(config.base_url)
        api_key = self._decrypt(config.api_key_ciphertext)
        started = monotonic()
        try:
            response = await self._http_client.post(
                self._chat_completions_url(config.base_url),
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": config.model_name,
                    "messages": [{"role": "user", "content": "请只回复 OK。"}],
                    "max_tokens": 16,
                },
                timeout=httpx.Timeout(config.timeout_seconds),
            )
            response.raise_for_status()
            payload = response.json()
            content = payload["choices"][0]["message"]["content"]
            # Reasoning models can spend the small test budget on hidden thinking and
            # return an empty content string. A structurally valid 2xx response is
            # sufficient to prove that the endpoint, key and model are reachable.
            if not isinstance(content, str):
                raise TypeError("response content is missing")
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            raise DomainError(
                code=ErrorCode.MODEL_CONNECTION_FAILED,
                message="模型连接测试失败，请检查接口地址、API Key 和模型名称。",
                status_code=502,
                retryable=isinstance(exc, (httpx.TimeoutException, httpx.NetworkError)),
                details={"model_config_id": model_config_id},
            ) from exc
        usage = payload.get("usage") if isinstance(payload, dict) else None
        usage = usage if isinstance(usage, dict) else {}
        return ModelConnectionTestResponse(
            ok=True,
            message="模型连接成功。",
            model_name=config.model_name,
            duration_ms=max(0, round((monotonic() - started) * 1000)),
            prompt_tokens=self._token(usage.get("prompt_tokens")),
            completion_tokens=self._token(usage.get("completion_tokens")),
            total_tokens=self._token(usage.get("total_tokens")),
        )

    async def aclose(self) -> None:
        if self._owns_client:
            await self._http_client.aclose()

    async def _require(self, user_id: str, model_config_id: str) -> UserModelConfig:
        config = await self._repository.get(user_id, model_config_id)
        if config is None:
            raise self._not_found(model_config_id)
        return config

    def _ensure_user_models_enabled(self) -> None:
        if not self._user_models_enabled or self._server_runtime is not None:
            self._raise_server_managed()

    @staticmethod
    def _raise_server_managed() -> None:
        raise DomainError(
            code=ErrorCode.ACTION_NOT_ALLOWED,
            message="模型由云服务器统一配置，无需在账号中设置。",
            status_code=403,
        )

    def _encrypt(self, value: str) -> str:
        try:
            return self._cipher.encrypt(value)
        except RuntimeError as exc:
            raise self._unavailable() from exc

    def _decrypt(self, value: str) -> str:
        try:
            return self._cipher.decrypt(value)
        except RuntimeError as exc:
            raise self._unavailable() from exc

    @staticmethod
    def _key_hint(api_key: str) -> str:
        return f"••••{api_key[-4:]}" if len(api_key) > 4 else "••••"

    @staticmethod
    def _chat_completions_url(base_url: str) -> str:
        return base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"

    @staticmethod
    def _token(value: object) -> int | None:
        return value if type(value) is int and value >= 0 else None

    @staticmethod
    def _out(config: UserModelConfig) -> ModelConfigOut:
        return ModelConfigOut(
            model_config_id=config.model_config_id,
            display_name=config.display_name,
            base_url=config.base_url,
            api_key_hint=config.api_key_hint,
            model_name=config.model_name,
            api_format=config.api_format,
            json_mode=config.json_mode,
            timeout_seconds=config.timeout_seconds,
            is_default=config.is_default,
            enabled=config.enabled,
            created_at=config.created_at,
            updated_at=config.updated_at,
        )

    @staticmethod
    def _not_found(model_config_id: str) -> DomainError:
        return DomainError(
            code=ErrorCode.MODEL_CONFIG_NOT_FOUND,
            message="未找到这个模型配置。",
            status_code=404,
            details={"model_config_id": model_config_id},
        )

    @staticmethod
    def _conflict() -> DomainError:
        return DomainError(
            code=ErrorCode.MODEL_CONFIG_CONFLICT,
            message="模型配置名称已被使用。",
            status_code=409,
        )

    @staticmethod
    def _unavailable() -> DomainError:
        return DomainError(
            code=ErrorCode.MODEL_CONFIG_UNAVAILABLE,
            message="服务器尚未完成模型密钥配置。",
            status_code=503,
        )
