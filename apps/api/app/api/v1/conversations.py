from typing import Annotated

from fastapi import APIRouter, Depends, Request, status

from app.api.dependencies import (
    CurrentUser,
    DeviceHeader,
    OwnedConversation,
    conversation_user,
    get_conversation_service,
    get_model_config_service,
    get_quota_service,
)
from app.api.responses import (
    CONVERSATION_ERROR_RESPONSES,
    READ_ERROR_RESPONSES,
    VALIDATION_ERROR_RESPONSES,
)
from app.schemas import (
    CompleteConversationRequest,
    ConfirmStoryCardRequest,
    ConversationResponse,
    CreateConversationRequest,
    GenerateDraftRequest,
    OrganizeConversationRequest,
    SelectConversationModelRequest,
    SkipQuestionRequest,
    SubmitTurnRequest,
    UpdateStoryCardRequest,
)
from app.schemas.conversation import ReviewDraftRequest
from app.services.conversation import ConversationService
from app.services.entities import User
from app.services.model_configs import ModelConfigService
from app.services.photo import photo_opening
from app.services.quota import QuotaService

router = APIRouter(prefix="/conversations", tags=["conversations"])
Service = Annotated[ConversationService, Depends(get_conversation_service)]
Models = Annotated[ModelConfigService, Depends(get_model_config_service)]


@router.get("/photo-mode", operation_id="photoMode")
async def photo_mode(request: Request, user: Annotated[User | None, Depends(conversation_user)]) -> dict[str, bool]:
    return {"enabled": request.app.state.settings.vision_enabled}


@router.post(
    "",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="createConversation",
    summary="创建故事会话",
    responses=VALIDATION_ERROR_RESPONSES,
)
async def create_conversation(
    body: CreateConversationRequest,
    service: Service,
    models: Models,
    request: Request,
    user: Annotated[User | None, Depends(conversation_user)],
) -> ConversationResponse:
    profile = body.profile or (user.profile if user else None)
    model_config_id = (
        await models.initial_selection(user, body.model_config_id) if user is not None else None
    )
    opening = await photo_opening(request.app.state.settings, body.photo_start, body.photo_jpeg)
    response = await service.create(
        body.request_id,
        profile,
        user.user_id if user else None,
        model_config_id,
        opening=opening,
    )
    request.state.conversation_id = response.conversation_id
    return response


@router.get(
    "/{conversation_id}",
    response_model=ConversationResponse,
    operation_id="getConversation",
    summary="读取或恢复会话",
    responses=READ_ERROR_RESPONSES,
)
async def get_conversation(conversation_id: OwnedConversation, service: Service) -> ConversationResponse:
    return await service.get(conversation_id)


@router.patch(
    "/{conversation_id}/model",
    response_model=ConversationResponse,
    operation_id="selectConversationModel",
    summary="切换当前会话使用的模型",
    responses=CONVERSATION_ERROR_RESPONSES,
)
async def select_conversation_model(
    conversation_id: OwnedConversation,
    body: SelectConversationModelRequest,
    service: Service,
    models: Models,
    user: CurrentUser,
) -> ConversationResponse:
    model_config_id = await models.validate_selection(user, body.model_config_id)
    return await service.select_model(
        conversation_id,
        request_id=body.request_id,
        expected_version=body.expected_version,
        model_config_id=model_config_id,
    )


@router.post(
    "/{conversation_id}/turns",
    response_model=ConversationResponse,
    operation_id="submitConversationTurn",
    summary="提交一轮回答",
    responses=CONVERSATION_ERROR_RESPONSES,
)
async def submit_turn(
    conversation_id: OwnedConversation, body: SubmitTurnRequest, service: Service
) -> ConversationResponse:
    return await service.submit_turn(
        conversation_id,
        preferences=body.user_preferences,
        request_id=body.request_id,
        expected_version=body.expected_version,
        answer=body.answer,
    )


@router.post(
    "/{conversation_id}/skip",
    response_model=ConversationResponse,
    operation_id="skipConversationQuestion",
    summary="跳过当前问题",
    responses=CONVERSATION_ERROR_RESPONSES,
)
async def skip_question(
    conversation_id: OwnedConversation, body: SkipQuestionRequest, service: Service
) -> ConversationResponse:
    return await service.skip_question(
        conversation_id,
        preferences=body.user_preferences,
        request_id=body.request_id,
        expected_version=body.expected_version,
    )


@router.post(
    "/{conversation_id}/organize",
    response_model=ConversationResponse,
    operation_id="organizeConversation",
    summary="提前整理故事卡",
    responses=CONVERSATION_ERROR_RESPONSES,
)
async def organize_conversation(
    conversation_id: OwnedConversation, body: OrganizeConversationRequest, service: Service
) -> ConversationResponse:
    return await service.organize(
        conversation_id,
        intent=body.intent,
        preferences=body.user_preferences,
        request_id=body.request_id,
        expected_version=body.expected_version,
    )


@router.patch(
    "/{conversation_id}/story-card",
    response_model=ConversationResponse,
    operation_id="updateStoryCard",
    summary="修改故事卡",
    responses=CONVERSATION_ERROR_RESPONSES,
)
async def update_story_card(
    conversation_id: OwnedConversation, body: UpdateStoryCardRequest, service: Service
) -> ConversationResponse:
    return await service.update_story_card(
        conversation_id,
        request_id=body.request_id,
        expected_version=body.expected_version,
        story_card=body.story_card,
    )


@router.post(
    "/{conversation_id}/story-card/confirm",
    response_model=ConversationResponse,
    operation_id="confirmStoryCard",
    summary="确认故事卡",
    responses=CONVERSATION_ERROR_RESPONSES,
)
async def confirm_story_card(
    conversation_id: OwnedConversation, body: ConfirmStoryCardRequest, service: Service
) -> ConversationResponse:
    return await service.confirm_story_card(
        conversation_id,
        request_id=body.request_id,
        expected_version=body.expected_version,
    )


@router.post(
    "/{conversation_id}/draft/review",
    response_model=ConversationResponse,
    operation_id="reviewDraft",
    summary="确认本篇补充内容或重新核查修改后的正文",
    responses=CONVERSATION_ERROR_RESPONSES,
)
async def review_draft(
    conversation_id: OwnedConversation, body: ReviewDraftRequest, service: Service
) -> ConversationResponse:
    return await service.review_draft(conversation_id, body)


@router.post(
    "/{conversation_id}/draft",
    response_model=ConversationResponse,
    operation_id="generateDraft",
    summary="生成或重新生成短文",
    responses=CONVERSATION_ERROR_RESPONSES,
)
async def generate_draft(
    conversation_id: OwnedConversation,
    body: GenerateDraftRequest,
    service: Service,
    quota: Annotated[QuotaService, Depends(get_quota_service)],
    user: Annotated[User | None, Depends(conversation_user)],
    device_header: DeviceHeader = None,
) -> ConversationResponse:
    # The first draft of a conversation uses the free allowance; regenerating it is free.
    reserved = False
    if quota.enabled and not (user and user.is_admin) and (await service.get(conversation_id)).draft is None:
        device_id = quota.validate_device_id(device_header)
        reserved = await quota.reserve(
            device_id=device_id,
            user_id=user.user_id if user else None,
            conversation_id=conversation_id,
        )
    try:
        return await service.generate_draft(
            conversation_id,
            preferences=body.user_preferences,
            request_id=body.request_id,
            expected_version=body.expected_version,
        )
    except BaseException:
        # A failed or rejected generation must not burn the user's only free attempt.
        if reserved:
            await quota.release(conversation_id)
        raise


@router.post(
    "/{conversation_id}/complete",
    response_model=ConversationResponse,
    operation_id="completeConversation",
    summary="完成故事",
    responses=CONVERSATION_ERROR_RESPONSES,
)
async def complete_conversation(
    conversation_id: OwnedConversation, body: CompleteConversationRequest, service: Service
) -> ConversationResponse:
    return await service.complete(
        conversation_id,
        request_id=body.request_id,
        expected_version=body.expected_version,
    )
