from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.ext.asyncio import AsyncEngine

from app.agent.contracts import AGENT_WORKFLOW_VERSION, WorkflowTask
from app.agent.dify_client import DifyClient
from app.agent.dify_gateway import DifyAgentGateway
from app.agent.mock_gateway import MockAgentGateway
from app.api.errors import register_error_handlers
from app.api.v1.router import router as v1_router
from app.core import Settings, get_settings
from app.core.request_logging import request_logging_middleware
from app.db import (
    PostgresConversationRepository,
    PostgresWorkflowRunRecorder,
    create_database_engine,
    create_session_factory,
)
from app.services.conversation import ConversationService
from app.services.repositories import InMemoryConversationRepository


def create_app(
    conversation_service: ConversationService | None = None,
    *,
    settings: Settings | None = None,
) -> FastAPI:
    configured_settings = settings or get_settings()
    database_engine: AsyncEngine | None = None
    dify_gateway: DifyAgentGateway | None = None

    if conversation_service is None:
        raw_keys: dict[str, str] = {}
        if configured_settings.agent_backend == "dify":
            if configured_settings.storage_backend != "postgres":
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
        else:
            repository = InMemoryConversationRepository()

        if configured_settings.agent_backend == "dify":
            assert session_factory is not None
            client = DifyClient(
                base_url=configured_settings.dify_base_url,
                api_keys={WorkflowTask(name): value for name, value in raw_keys.items()},
                timeout_seconds=configured_settings.dify_timeout_seconds,
                max_retries=configured_settings.dify_max_retries,
                retry_backoff_seconds=configured_settings.dify_retry_backoff_seconds,
            )
            dify_gateway = DifyAgentGateway(
                client,
                PostgresWorkflowRunRecorder(session_factory),
                workflow_version=configured_settings.dify_workflow_version,
            )
            agent = dify_gateway
        else:
            agent = MockAgentGateway()

        conversation_service = ConversationService(
            repository=repository,
            agent=agent,
        )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        if dify_gateway is not None:
            await dify_gateway.aclose()
        if database_engine is not None:
            await database_engine.dispose()

    application = FastAPI(
        title="StoryGlow API",
        version="0.7.0",
        description="Backend, conversation state, and Dify Agent Harness for StoryGlow AI.",
        lifespan=lifespan,
    )
    application.state.conversation_service = conversation_service
    application.state.settings = configured_settings
    application.state.database_engine = database_engine
    application.state.agent_backend = configured_settings.agent_backend
    application.add_middleware(
        CORSMiddleware,
        allow_origins=configured_settings.cors_origins(),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["Content-Type", "X-Request-ID"],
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
