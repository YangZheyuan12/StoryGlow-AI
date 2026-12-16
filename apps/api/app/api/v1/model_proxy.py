from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.dependencies import get_model_proxy_service
from app.api.responses import VALIDATION_ERROR_RESPONSES
from app.schemas import ErrorResponse, ModelProxyRequest, ModelProxyResponse
from app.services.model_proxy import ModelProxyService

router = APIRouter(prefix="/internal/model-proxy", tags=["internal-model-proxy"])
run_token_scheme = HTTPBearer(
    auto_error=False,
    scheme_name="ModelProxyRunToken",
    description="由 StoryGlow 后端签发的短期单次模型运行凭证",
)
RunToken = Annotated[HTTPAuthorizationCredentials | None, Depends(run_token_scheme)]
Proxy = Annotated[ModelProxyService, Depends(get_model_proxy_service)]


@router.post(
    "/chat-completions",
    response_model=ModelProxyResponse,
    operation_id="runInternalModelProxy",
    summary="使用会话绑定模型完成一次内部 Chat Completions 调用",
    responses={
        **VALIDATION_ERROR_RESPONSES,
        401: {"model": ErrorResponse, "description": "运行凭证无效或过期"},
        409: {"model": ErrorResponse, "description": "运行凭证已被使用"},
        502: {"model": ErrorResponse, "description": "模型供应商调用失败"},
        503: {"model": ErrorResponse, "description": "模型代理尚未配置"},
    },
)
async def run_model_proxy(
    body: ModelProxyRequest,
    proxy: Proxy,
    credentials: RunToken,
) -> ModelProxyResponse:
    token = credentials.credentials if credentials is not None else None
    return await proxy.run(token, body)
