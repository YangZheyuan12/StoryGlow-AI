from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, status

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
    CommunityProfileOut,
    ConversationListResponse,
    CreateCommentRequest,
    DeleteAccountRequest,
    LoginRequest,
    NotificationListResponse,
    ProfileOverview,
    PublishedStoryOut,
    QuotaStatus,
    RegisterRequest,
    ReportStoryRequest,
    SocialActionResponse,
    StoryCommentOut,
    StoryLikeResponse,
    UpdateMeRequest,
    UpdateStoryVisibilityRequest,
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
    "/overview",
    response_model=ProfileOverview,
    operation_id="getMyOverview",
    summary="我的页面统计与最近故事",
    responses=UNAUTHORIZED_RESPONSE,
)
async def get_my_overview(user: CurrentUser, accounts: Accounts) -> ProfileOverview:
    return await accounts.overview(user)


@me_router.post(
    "/material-favorites/{material_id}",
    response_model=ProfileOverview,
    operation_id="favoriteMaterial",
    summary="收藏素材",
    responses=UNAUTHORIZED_RESPONSE,
)
async def favorite_material(
    material_id: Annotated[str, Path(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")],
    user: CurrentUser,
    accounts: Accounts,
) -> ProfileOverview:
    return await accounts.set_material_favorite(user, material_id, favorite=True)


@me_router.delete(
    "/material-favorites/{material_id}",
    response_model=ProfileOverview,
    operation_id="unfavoriteMaterial",
    summary="取消收藏素材",
    responses=UNAUTHORIZED_RESPONSE,
)
async def unfavorite_material(
    material_id: Annotated[str, Path(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")],
    user: CurrentUser,
    accounts: Accounts,
) -> ProfileOverview:
    return await accounts.set_material_favorite(user, material_id, favorite=False)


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
    "/community/stories/{story_id}/like",
    response_model=StoryLikeResponse,
    operation_id="likeCommunityStory",
    summary="点赞社区故事",
    responses=UNAUTHORIZED_RESPONSE,
)
async def like_community_story(
    story_id: str, user: CurrentUser, accounts: Accounts
) -> StoryLikeResponse:
    return await accounts.set_story_like(user, story_id, liked=True)


@community_router.delete(
    "/community/stories/{story_id}/like",
    response_model=StoryLikeResponse,
    operation_id="unlikeCommunityStory",
    summary="取消点赞社区故事",
    responses=UNAUTHORIZED_RESPONSE,
)
async def unlike_community_story(
    story_id: str, user: CurrentUser, accounts: Accounts
) -> StoryLikeResponse:
    return await accounts.set_story_like(user, story_id, liked=False)


@community_router.post(
    "/community/stories/{story_id}/comments",
    response_model=StoryCommentOut,
    status_code=status.HTTP_201_CREATED,
    operation_id="commentCommunityStory",
    summary="评论或回复社区故事",
    responses={**UNAUTHORIZED_RESPONSE, **VALIDATION_ERROR_RESPONSES},
)
async def comment_community_story(
    story_id: str,
    body: CreateCommentRequest,
    user: CurrentUser,
    accounts: Accounts,
) -> StoryCommentOut:
    return await accounts.add_comment(
        user,
        story_id,
        content=body.content,
        parent_comment_id=body.parent_comment_id,
    )


@community_router.delete(
    "/community/comments/{comment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="deleteCommunityComment",
    summary="删除自己的评论",
    responses=UNAUTHORIZED_RESPONSE,
)
async def delete_community_comment(
    comment_id: str, user: CurrentUser, accounts: Accounts
) -> Response:
    await accounts.delete_comment(user, comment_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@me_router.get(
    "/notifications",
    response_model=NotificationListResponse,
    operation_id="listMyNotifications",
    summary="互动消息中心",
    responses=UNAUTHORIZED_RESPONSE,
)
async def list_my_notifications(
    user: CurrentUser,
    accounts: Accounts,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> NotificationListResponse:
    return await accounts.notifications(user, limit=limit)


@me_router.post(
    "/notifications/read",
    response_model=SocialActionResponse,
    operation_id="markMyNotificationsRead",
    summary="将互动消息标为已读",
    responses=UNAUTHORIZED_RESPONSE,
)
async def mark_my_notifications_read(
    user: CurrentUser, accounts: Accounts
) -> SocialActionResponse:
    return await accounts.mark_notifications_read(user)


@community_router.get(
    "/community/users/{user_id}",
    response_model=CommunityProfileOut,
    operation_id="getCommunityProfile",
    summary="查看用户的故事空间",
    responses=UNAUTHORIZED_RESPONSE,
)
async def get_community_profile(
    user_id: str, user: CurrentUser, accounts: Accounts
) -> CommunityProfileOut:
    return await accounts.community_profile(user, user_id)


@community_router.patch(
    "/community/stories/{story_id}/visibility",
    response_model=PublishedStoryOut,
    operation_id="updateStoryVisibility",
    summary="设置故事为公开或仅自己可见",
    responses={**UNAUTHORIZED_RESPONSE, **VALIDATION_ERROR_RESPONSES},
)
async def update_story_visibility(
    story_id: str,
    body: UpdateStoryVisibilityRequest,
    user: CurrentUser,
    accounts: Accounts,
) -> PublishedStoryOut:
    return await accounts.set_story_visibility(user, story_id, body.visibility)


@community_router.post(
    "/community/users/{user_id}/block",
    response_model=SocialActionResponse,
    operation_id="blockCommunityUser",
    summary="屏蔽用户",
    responses=UNAUTHORIZED_RESPONSE,
)
async def block_community_user(
    user_id: str, user: CurrentUser, accounts: Accounts
) -> SocialActionResponse:
    return await accounts.set_user_block(user, user_id, blocked=True)


@community_router.delete(
    "/community/users/{user_id}/block",
    response_model=SocialActionResponse,
    operation_id="unblockCommunityUser",
    summary="取消屏蔽用户",
    responses=UNAUTHORIZED_RESPONSE,
)
async def unblock_community_user(
    user_id: str, user: CurrentUser, accounts: Accounts
) -> SocialActionResponse:
    return await accounts.set_user_block(user, user_id, blocked=False)


@community_router.post(
    "/community/stories/{story_id}/report",
    response_model=SocialActionResponse,
    operation_id="reportCommunityStory",
    summary="举报社区故事",
    responses={**UNAUTHORIZED_RESPONSE, **VALIDATION_ERROR_RESPONSES},
)
async def report_community_story(
    story_id: str,
    body: ReportStoryRequest,
    user: CurrentUser,
    accounts: Accounts,
) -> SocialActionResponse:
    return await accounts.report_story(
        user, story_id, reason=body.reason, details=body.details
    )


@community_router.post(
    "/conversations/{conversation_id}/publish",
    response_model=PublishedStoryOut,
    status_code=status.HTTP_201_CREATED,
    operation_id="publishStory",
    summary="发布成稿到社区",
    responses={
        **UNAUTHORIZED_RESPONSE,
        404: {"model": ErrorResponse, "description": "会话不存在"},
        409: {"model": ErrorResponse, "description": "成稿尚未生成"},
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
