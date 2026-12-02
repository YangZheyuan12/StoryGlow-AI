from typing import Annotated

from fastapi import APIRouter, Depends, Request, status

from app.api.dependencies import get_conversation_service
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
    SubmitTurnRequest,
    UpdateStoryCardRequest,
)
from app.services.conversation import ConversationService

router = APIRouter(prefix="/conversations", tags=["conversations"])
Service = Annotated[ConversationService, Depends(get_conversation_service)]


@router.post(
    "",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="createConversation",
    summary="创建故事会话",
    responses=VALIDATION_ERROR_RESPONSES,
)
async def create_conversation(
    body: CreateConversationRequest, service: Service, request: Request
) -> ConversationResponse:
    response = await service.create(body.request_id)
    request.state.conversation_id = response.conversation_id
    return response


@router.get(
    "/{conversation_id}",
    response_model=ConversationResponse,
    operation_id="getConversation",
    summary="读取或恢复会话",
    responses=READ_ERROR_RESPONSES,
)
async def get_conversation(conversation_id: str, service: Service) -> ConversationResponse:
    return await service.get(conversation_id)


@router.post(
    "/{conversation_id}/turns",
    response_model=ConversationResponse,
    operation_id="submitConversationTurn",
    summary="提交一轮回答",
    responses=CONVERSATION_ERROR_RESPONSES,
)
async def submit_turn(
    conversation_id: str, body: SubmitTurnRequest, service: Service
) -> ConversationResponse:
    return await service.submit_turn(
        conversation_id,
        request_id=body.request_id,
        expected_version=body.expected_version,
        answer=body.answer,
    )


@router.post(
    "/{conversation_id}/organize",
    response_model=ConversationResponse,
    operation_id="organizeConversation",
    summary="提前整理故事卡",
    responses=CONVERSATION_ERROR_RESPONSES,
)
async def organize_conversation(
    conversation_id: str, body: OrganizeConversationRequest, service: Service
) -> ConversationResponse:
    return await service.organize(
        conversation_id,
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
    conversation_id: str, body: UpdateStoryCardRequest, service: Service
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
    conversation_id: str, body: ConfirmStoryCardRequest, service: Service
) -> ConversationResponse:
    return await service.confirm_story_card(
        conversation_id,
        request_id=body.request_id,
        expected_version=body.expected_version,
    )


@router.post(
    "/{conversation_id}/draft",
    response_model=ConversationResponse,
    operation_id="generateDraft",
    summary="生成或重新生成短文",
    responses=CONVERSATION_ERROR_RESPONSES,
)
async def generate_draft(
    conversation_id: str, body: GenerateDraftRequest, service: Service
) -> ConversationResponse:
    return await service.generate_draft(
        conversation_id,
        request_id=body.request_id,
        expected_version=body.expected_version,
    )


@router.post(
    "/{conversation_id}/complete",
    response_model=ConversationResponse,
    operation_id="completeConversation",
    summary="完成故事",
    responses=CONVERSATION_ERROR_RESPONSES,
)
async def complete_conversation(
    conversation_id: str, body: CompleteConversationRequest, service: Service
) -> ConversationResponse:
    return await service.complete(
        conversation_id,
        request_id=body.request_id,
        expected_version=body.expected_version,
    )
