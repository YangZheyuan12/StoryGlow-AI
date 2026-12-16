from typing import Annotated

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.schemas import ErrorCode
from app.services.accounts import AccountService
from app.services.conversation import ConversationService
from app.services.entities import User
from app.services.errors import DomainError
from app.services.model_configs import ModelConfigService
from app.services.model_proxy import ModelProxyService
from app.services.model_runs import ModelUsageService
from app.services.quota import QuotaService

bearer_scheme = HTTPBearer(auto_error=False, description="登录后获得的会话令牌")
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)]


def get_conversation_service(request: Request) -> ConversationService:
    return request.app.state.conversation_service


def get_quota_service(request: Request) -> QuotaService:
    return request.app.state.quota_service


def get_account_service(request: Request) -> AccountService:
    return request.app.state.account_service


def get_model_config_service(request: Request) -> ModelConfigService:
    return request.app.state.model_config_service


def get_model_proxy_service(request: Request) -> ModelProxyService:
    return request.app.state.model_proxy_service


def get_model_usage_service(request: Request) -> ModelUsageService:
    return request.app.state.model_usage_service


async def require_user(
    credentials: Credentials,
    accounts: Annotated[AccountService, Depends(get_account_service)],
) -> User:
    return await accounts.authenticate(credentials.credentials if credentials else None)


async def conversation_user(
    request: Request,
    credentials: Credentials,
    accounts: Annotated[AccountService, Depends(get_account_service)],
) -> User | None:
    """Authenticate conversation routes unless AUTH_REQUIRED=false (local demos and tests)."""
    if not request.app.state.settings.auth_required:
        return None
    return await accounts.authenticate(credentials.credentials if credentials else None)


async def owned_conversation_id(
    conversation_id: str,
    user: Annotated[User | None, Depends(conversation_user)],
    service: Annotated[ConversationService, Depends(get_conversation_service)],
) -> str:
    """Return the path id only when the caller owns it; others see the same 404 as a missing id."""
    if user is not None:
        owner = await service.owner_of(conversation_id)
        if owner != user.user_id:
            raise DomainError(
                code=ErrorCode.CONVERSATION_NOT_FOUND,
                message="未找到这个会话。",
                status_code=404,
                details={"conversation_id": conversation_id},
            )
    return conversation_id


DeviceHeader = Annotated[str | None, Header(alias="X-Device-Id")]
CurrentUser = Annotated[User, Depends(require_user)]
OwnedConversation = Annotated[str, Depends(owned_conversation_id)]
