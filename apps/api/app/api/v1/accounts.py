from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.dependencies import (
    Credentials,
    CurrentUser,
    DeviceHeader,
    get_account_service,
    get_quota_service,
)
from app.api.responses import UNAUTHORIZED_RESPONSE, VALIDATION_ERROR_RESPONSES
from app.schemas import ErrorResponse
from app.schemas.account import (
    AccountExport,
    AuthResponse,
    CommunityListResponse,
    ConversationListResponse,
    DeleteAccountRequest,
    LoginRequest,
    PublishedStoryOut,
    QuotaStatus,
    RegisterRequest,
    UpdateMeRequest,
    UserOut,
)
from app.services.accounts import AccountService
from app.services.quota import DEVICE_ID_PATTERN, QuotaService

Accounts = Annotated[AccountService, Depends(get_account_service)]

auth_router = APIRouter(prefix="/auth", tags=["auth"])
me_router = APIRouter(prefix="/me", tags=["me"])
community_router = APIRouter(tags=["community"])

_AUTH_ERRORS = {
    **VALIDATION_ERROR_RESPONSES,
    403: {"model": ErrorResponse, "description": "邀请码不正确"},
    409: {"model": ErrorResponse, "description": "用户名已被使用"},
    429: {"model": ErrorResponse, "description": "登录尝试过多"},
}


@auth_router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="registerUser",
    summary="注册账号并登录",
    responses=_AUTH_ERRORS,
)
async def register(body: RegisterRequest, accounts: Accounts) -> AuthResponse:
    return await accounts.register(
        username=body.username,
        password=body.password,
        display_name=body.display_name,
        invite_code=body.invite_code,
        profile=body.profile,
    )


@auth_router.post(
    "/login",
    response_model=AuthResponse,
    operation_id="loginUser",
    summary="账号密码登录",
    responses=_AUTH_ERRORS,
)
async def login(body: LoginRequest, accounts: Accounts) -> AuthResponse:
    return await accounts.login(username=body.username, password=body.password)


@auth_router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="logoutUser",
    summary="退出登录",
    responses=UNAUTHORIZED_RESPONSE,
)
async def logout(
    accounts: Accounts,
    user: CurrentUser,
    credentials: Credentials,
) -> Response:
    del user
    assert credentials is not None  # CurrentUser already rejected anonymous callers
    await accounts.logout(credentials.credentials)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@me_router.get(
    "",
    response_model=UserOut,
    operation_id="getMe",
    summary="读取当前用户",
    responses=UNAUTHORIZED_RESPONSE,
)
async def get_me(user: CurrentUser, accounts: Accounts) -> UserOut:
    return accounts.to_user_out(user)


@me_router.patch(
    "",
    response_model=UserOut,
    operation_id="updateMe",
    summary="修改昵称或个人资料",
    responses={**VALIDATION_ERROR_RESPONSES},
)
async def update_me(body: UpdateMeRequest, user: CurrentUser, accounts: Accounts) -> UserOut:
    return await accounts.update_me(user, display_name=body.display_name, profile=body.profile)


@me_router.get(
    "/quota",
    response_model=QuotaStatus,
    operation_id="getMyQuota",
    summary="查看免费生成额度",
    responses=UNAUTHORIZED_RESPONSE,
)
async def get_my_quota(
    user: CurrentUser,
    quota: Annotated[QuotaService, Depends(get_quota_service)],
    device_header: DeviceHeader = None,
) -> QuotaStatus:
    if user.is_admin:
        return QuotaStatus(limit=0, used=0, remaining=0, unlimited=True)
    valid = device_header and DEVICE_ID_PATTERN.fullmatch(device_header)
    device_id = device_header if valid else None
    return QuotaStatus(**await quota.status(device_id=device_id, user_id=user.user_id))


@me_router.get(
    "/conversations",
    response_model=ConversationListResponse,
    operation_id="listMyConversations",
    summary="我的故事列表",
    responses=UNAUTHORIZED_RESPONSE,
)
async def list_my_conversations(user: CurrentUser, accounts: Accounts) -> ConversationListResponse:
    return await accounts.list_conversations(user)


@me_router.get(
    "/export",
    response_model=AccountExport,
    operation_id="exportMyData",
    summary="导出我的全部数据",
    responses=UNAUTHORIZED_RESPONSE,
)
async def export_my_data(
    user: CurrentUser, accounts: Accounts, response: Response
) -> AccountExport:
    response.headers["Content-Disposition"] = 'attachment; filename="storyglow-export.json"'
    return await accounts.export(user)


@me_router.post(
    "/delete",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="deleteMyAccount",
    summary="注销账号并永久删除全部数据",
    responses={**VALIDATION_ERROR_RESPONSES, 429: _AUTH_ERRORS[429]},
)
async def delete_my_account(
    body: DeleteAccountRequest, user: CurrentUser, accounts: Accounts
) -> Response:
    await accounts.delete_account(user, password=body.password)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@community_router.get(
    "/community/stories",
    response_model=CommunityListResponse,
    operation_id="listCommunityStories",
    summary="社区故事列表",
    responses=UNAUTHORIZED_RESPONSE,
)
async def list_community_stories(
    user: CurrentUser,
    accounts: Accounts,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> CommunityListResponse:
    return await accounts.community(user, limit=limit, offset=offset)


@community_router.post(
    "/conversations/{conversation_id}/publish",
    response_model=PublishedStoryOut,
    status_code=status.HTTP_201_CREATED,
    operation_id="publishStory",
    summary="发布成稿到社区",
    responses={
        **UNAUTHORIZED_RESPONSE,
        404: {"model": ErrorResponse, "description": "会话不存在"},
        409: {"model": ErrorResponse, "description": "成稿未生成或未通过检查"},
    },
)
async def publish_story(
    conversation_id: str, user: CurrentUser, accounts: Accounts
) -> PublishedStoryOut:
    return await accounts.publish(user, conversation_id)


@community_router.delete(
    "/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="deleteMyConversation",
    summary="删除本人故事、聊天记录和社区发布",
    responses={**UNAUTHORIZED_RESPONSE, 404: {"description": "没有找到这篇故事"}},
)
async def delete_my_conversation(
    conversation_id: str, user: CurrentUser, accounts: Accounts
) -> Response:
    await accounts.delete_conversation(user, conversation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@community_router.delete(
    "/conversations/{conversation_id}/publish",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="unpublishStory",
    summary="撤回已发布的故事",
    responses=UNAUTHORIZED_RESPONSE,
)
async def unpublish_story(
    conversation_id: str, user: CurrentUser, accounts: Accounts
) -> Response:
    await accounts.unpublish(user, conversation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
