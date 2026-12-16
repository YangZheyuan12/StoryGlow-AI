from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import CurrentUser, get_model_usage_service
from app.api.responses import UNAUTHORIZED_RESPONSE
from app.schemas import ModelUsageResponse
from app.services.model_runs import ModelUsageService

Usage = Annotated[ModelUsageService, Depends(get_model_usage_service)]

router = APIRouter(prefix="/me/model-usage", tags=["models"])


@router.get(
    "",
    response_model=ModelUsageResponse,
    operation_id="getMyModelUsage",
    summary="读取我的模型 Token 用量和最近调用",
    responses=UNAUTHORIZED_RESPONSE,
)
async def get_model_usage(
    user: CurrentUser,
    usage: Usage,
    conversation_id: str | None = Query(default=None, min_length=1, max_length=100),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> ModelUsageResponse:
    return await usage.get(
        user,
        conversation_id=conversation_id,
        limit=limit,
        offset=offset,
    )
