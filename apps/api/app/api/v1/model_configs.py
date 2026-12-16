from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.api.dependencies import CurrentUser, get_model_config_service
from app.api.responses import UNAUTHORIZED_RESPONSE, VALIDATION_ERROR_RESPONSES
from app.schemas import ErrorResponse
from app.schemas.model_config import (
    CreateModelConfigRequest,
    ModelConfigListResponse,
    ModelConfigOut,
    ModelConnectionTestResponse,
    UpdateModelConfigRequest,
)
from app.services.model_configs import ModelConfigService

Models = Annotated[ModelConfigService, Depends(get_model_config_service)]

router = APIRouter(prefix="/me/models", tags=["models"])

_MODEL_ERRORS = {
    **UNAUTHORIZED_RESPONSE,
    **VALIDATION_ERROR_RESPONSES,
    404: {"model": ErrorResponse, "description": "模型配置不存在"},
    409: {"model": ErrorResponse, "description": "模型配置名称冲突"},
    503: {"model": ErrorResponse, "description": "服务器模型密钥配置未完成"},
}


@router.get(
    "",
    response_model=ModelConfigListResponse,
    operation_id="listMyModels",
    summary="读取我的模型配置",
    responses=UNAUTHORIZED_RESPONSE,
)
async def list_models(user: CurrentUser, models: Models) -> ModelConfigListResponse:
    return await models.list(user)


@router.post(
    "",
    response_model=ModelConfigOut,
    status_code=status.HTTP_201_CREATED,
    operation_id="createMyModel",
    summary="添加模型配置",
    responses=_MODEL_ERRORS,
)
async def create_model(
    body: CreateModelConfigRequest, user: CurrentUser, models: Models
) -> ModelConfigOut:
    return await models.create(user, **body.model_dump())


@router.patch(
    "/{model_config_id}",
    response_model=ModelConfigOut,
    operation_id="updateMyModel",
    summary="修改模型配置",
    responses=_MODEL_ERRORS,
)
async def update_model(
    model_config_id: str,
    body: UpdateModelConfigRequest,
    user: CurrentUser,
    models: Models,
) -> ModelConfigOut:
    return await models.update(
        user,
        model_config_id,
        **body.model_dump(exclude_unset=True),
    )


@router.delete(
    "/{model_config_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="deleteMyModel",
    summary="删除模型配置",
    responses=_MODEL_ERRORS,
)
async def delete_model(
    model_config_id: str, user: CurrentUser, models: Models
) -> Response:
    await models.delete(user, model_config_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{model_config_id}/default",
    response_model=ModelConfigOut,
    operation_id="setMyDefaultModel",
    summary="设为默认模型",
    responses=_MODEL_ERRORS,
)
async def set_default_model(
    model_config_id: str, user: CurrentUser, models: Models
) -> ModelConfigOut:
    return await models.set_default(user, model_config_id)


@router.post(
    "/{model_config_id}/test",
    response_model=ModelConnectionTestResponse,
    operation_id="testMyModel",
    summary="测试模型连接",
    responses={
        **_MODEL_ERRORS,
        502: {"model": ErrorResponse, "description": "模型连接失败"},
    },
)
async def test_model(
    model_config_id: str, user: CurrentUser, models: Models
) -> ModelConnectionTestResponse:
    return await models.test_connection(user, model_config_id)
