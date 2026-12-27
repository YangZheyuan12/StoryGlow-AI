import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.ext.asyncio import AsyncEngine

from app.agent.contracts import AGENT_WORKFLOW_VERSION, WorkflowTask
from app.agent.dify_client import DifyClient
from app.agent.dify_gateway import DifyAgentGateway
from app.agent.mock_gateway import MockAgentGateway
from app.agent.run_recorder import InMemoryWorkflowRunRecorder
from app.api.errors import register_error_handlers
from app.api.v1.router import router as v1_router
from app.core import Settings, get_settings
from app.core.request_logging import request_logging_middleware
from app.db import (
    PostgresConversationRepository,
    PostgresModelConfigRepository,
    PostgresModelRunRepository,
    PostgresWorkflowRunRecorder,
    create_database_engine,
    create_session_factory,
)
from app.db.postgres_accounts import PostgresAccountRepository
from app.db.postgres_quota import PostgresQuotaRepository
from app.services.accounts import (
    AccountRepository,
    AccountService,
    InMemoryAccountRepository,
)
from app.services.conversation import ConversationService
from app.services.model_configs import (
    SYSTEM_MODEL_CONFIG_ID,
    InMemoryModelConfigRepository,
    ModelConfigRepository,
    ModelConfigService,
    RuntimeModelConfig,
)
from app.services.model_proxy import ModelProxyService, ModelRunTokenCodec
from app.services.model_runs import (
    InMemoryModelRunRepository,
    ModelRunRepository,
    ModelUsageService,
)
from app.services.quota import InMemoryQuotaRepository, QuotaRepository, QuotaService
from app.services.repositories import ConversationRepository, InMemoryConversationRepository


def create_app(
    conversation_service: ConversationService | None = None,
    *,
    settings: Settings | None = None,
    account_service: AccountService | None = None,
    quota_service: QuotaService | None = None,
    model_config_service: ModelConfigService | None = None,
    model_proxy_service: ModelProxyService | None = None,
    model_usage_service: ModelUsageService | None = None,
) -> FastAPI:
    configured_settings = settings or get_settings()
    database_engine: AsyncEngine | None = None
    dify_gateway: DifyAgentGateway | None = None
    account_repository: AccountRepository | None = None
    quota_repository: QuotaRepository | None = None
    conversation_repository: ConversationRepository | None = None
    model_config_repository: ModelConfigRepository | None = None
    model_run_repository: ModelRunRepository | None = None
    if (
        configured_settings.system_model_configured
        and not configured_settings.system_model_enabled
    ):
        raise RuntimeError(
            "When SYSTEM_MODEL_API_KEY is set, SYSTEM_MODEL_API_URL must use HTTPS and SYSTEM_MODEL_NAME must be configured"
        )
    server_model_runtime = (
        RuntimeModelConfig(
            model_config_id=SYSTEM_MODEL_CONFIG_ID,
            base_url=configured_settings.system_model_api_url.rstrip("/"),
            api_key=configured_settings.system_model_api_key,
            model_name=configured_settings.system_model_name,
            json_mode=configured_settings.system_model_json_mode,
            timeout_seconds=configured_settings.system_model_timeout_seconds,
        )
        if configured_settings.system_model_enabled
        else None
    )
    token_codec = ModelRunTokenCodec(
        configured_settings.model_proxy_signing_key,
        ttl_seconds=configured_settings.model_proxy_token_ttl_seconds,
    )
    if configured_settings.model_proxy_enabled and len(
        configured_settings.model_proxy_signing_key.encode()
    ) < 32:
        raise RuntimeError(
            "MODEL_PROXY_ENABLED=true requires MODEL_PROXY_SIGNING_KEY of at least 32 bytes"
        )
    if server_model_runtime is not None and not configured_settings.model_proxy_enabled:
        raise RuntimeError(
            "SYSTEM_MODEL_* requires MODEL_PROXY_ENABLED=true so Dify can use the shared model"
        )

    if conversation_service is None:
        raw_keys: dict[str, str] = {}
        if configured_settings.agent_backend == "dify":
            if (
                configured_settings.storage_backend != "postgres"
                and configured_settings.app_env.lower() != "development"
            ):
                raise RuntimeError("AGENT_BACKEND=dify requires STORAGE_BACKEND=postgres")
            if configured_settings.dify_workflow_version != AGENT_WORKFLOW_VERSION:
                raise RuntimeError(
                    "DIFY_WORKFLOW_VERSION does not match the backend Agent contract"
                )
            raw_keys = configured_settings.dify_task_api_keys()
            missing_keys = [name for name, value in raw_keys.items() if not value]
            if missing_keys:
                names = ", ".join(sorted(missing_keys))
                raise RuntimeError(f"Missing Dify API keys for: {names}")

        session_factory = None
        if configured_settings.storage_backend == "postgres":
            database_engine = create_database_engine(configured_settings.database_url)
            session_factory = create_session_factory(database_engine)
            repository = PostgresConversationRepository(session_factory)
            account_repository = PostgresAccountRepository(session_factory)
            quota_repository = PostgresQuotaRepository(session_factory)
            model_config_repository = PostgresModelConfigRepository(session_factory)
            model_run_repository = PostgresModelRunRepository(session_factory)
        else:
            repository = InMemoryConversationRepository()
            account_repository = InMemoryAccountRepository()
            quota_repository = InMemoryQuotaRepository()
            model_config_repository = InMemoryModelConfigRepository()
            model_run_repository = InMemoryModelRunRepository()

        if configured_settings.agent_backend == "dify":
            client = DifyClient(
                base_url=configured_settings.dify_base_url,
                api_keys={WorkflowTask(name): value for name, value in raw_keys.items()},
                unified_tasks=frozenset(
                    WorkflowTask(name) for name, key in raw_keys.items()
                    if key == configured_settings.dify_api_key
                ),
                timeout_seconds=configured_settings.dify_timeout_seconds,
                max_retries=configured_settings.dify_max_retries,
                retry_backoff_seconds=configured_settings.dify_retry_backoff_seconds,
            )
            async def proxy_succeeded(token: str) -> bool:
                run = await model_run_repository.get(token_codec.decode(token).model_run_id)
                return run is not None and run.status == "succeeded"

            dify_gateway = DifyAgentGateway(
                client,
                PostgresWorkflowRunRecorder(session_factory)
                if session_factory is not None
                else InMemoryWorkflowRunRecorder(),
                workflow_version=configured_settings.dify_workflow_version,
                proxy_succeeded=proxy_succeeded,
                model_run_token_issuer=(
                    token_codec if configured_settings.model_proxy_enabled else None
                ),
            )
            agent = dify_gateway
        else:
            agent = MockAgentGateway()

        conversation_repository = repository
        conversation_service = ConversationService(
            repository=repository,
            agent=agent,
            separate_questions=(
                configured_settings.agent_backend == "dify"
                and configured_settings.dify_workflow_mode == "four_branch"
            ),
            reuse_analysis_question_for_custom_models=(
                configured_settings.reuse_analysis_question_for_custom_models
            ),
            user_models_enabled=False,
            system_model_config_id=(
                SYSTEM_MODEL_CONFIG_ID if server_model_runtime is not None else None
            ),
        )

    if account_service is None:
        account_service = AccountService(
            account_repository or InMemoryAccountRepository(),
            conversation_repository or conversation_service.repository,
            invite_code=configured_settings.registration_invite_code,
            memory_runs=(
                model_run_repository
                if isinstance(model_run_repository, InMemoryModelRunRepository) else None
            ),
        )

    if model_config_service is None:
        model_config_service = ModelConfigService(
            model_config_repository or InMemoryModelConfigRepository(),
            encryption_key=configured_settings.model_config_encryption_key,
            server_runtime=server_model_runtime,
            user_models_enabled=False,
            allowed_urls=(
                frozenset(url.strip().rstrip("/") for url in configured_settings.model_provider_urls.split(",")
                          if url.strip().startswith("https://"))
                if configured_settings.agent_backend == "dify" or configured_settings.app_env == "production"
                else None
            ),
        )

    if model_proxy_service is None:
        model_proxy_service = ModelProxyService(
            model_config_service,
            model_run_repository or InMemoryModelRunRepository(),
            token_codec,
        )
    if model_usage_service is None:
        model_usage_service = ModelUsageService(
            model_run_repository or InMemoryModelRunRepository()
        )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        logging.getLogger("uvicorn.error.storyglow.dify").info(
            "[StoryGlow] agent_backend=%s storage=%s workflow_mode=%s",
            configured_settings.agent_backend, configured_settings.storage_backend,
            configured_settings.dify_workflow_mode,
        )
        yield
        if dify_gateway is not None:
            await dify_gateway.aclose()
        await model_config_service.aclose()
        await model_proxy_service.aclose()
        if database_engine is not None:
            await database_engine.dispose()

    docs_enabled = configured_settings.docs_enabled()
    application = FastAPI(
        title="StoryGlow API",
        version="0.7.0",
        description="Backend, conversation state, and Dify Agent Harness for StoryGlow AI.",
        lifespan=lifespan,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )
    application.state.conversation_service = conversation_service
    if quota_service is None:
        quota_service = QuotaService(
            quota_repository or InMemoryQuotaRepository(),
            configured_settings.free_generations_per_device,
        )
    application.state.quota_service = quota_service
    application.state.account_service = account_service
    application.state.model_config_service = model_config_service
    application.state.model_proxy_service = model_proxy_service
    application.state.model_usage_service = model_usage_service
    application.state.settings = configured_settings
    application.state.database_engine = database_engine
    application.state.agent_backend = configured_settings.agent_backend
    application.add_middleware(
        CORSMiddleware,
        allow_origins=configured_settings.cors_origins(),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-Request-ID", "X-Device-Id"],
        expose_headers=["X-Request-ID"],
    )
    application.middleware("http")(request_logging_middleware)
    register_error_handlers(application)
    application.include_router(v1_router)

    @application.get("/health", tags=["system"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return application


app = create_app()
