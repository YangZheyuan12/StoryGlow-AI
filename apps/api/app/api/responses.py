from app.schemas import ErrorResponse

UNAUTHORIZED_RESPONSE = {
    401: {"model": ErrorResponse, "description": "未登录或登录已过期"},
}

VALIDATION_ERROR_RESPONSES = {
    **UNAUTHORIZED_RESPONSE,
    422: {"model": ErrorResponse, "description": "请求输入缺失或格式不正确"},
    500: {"model": ErrorResponse, "description": "系统内部错误"},
}

CONVERSATION_ERROR_RESPONSES = {
    403: {"model": ErrorResponse, "description": "免费生成额度已用完"},
    **UNAUTHORIZED_RESPONSE,
    404: {"model": ErrorResponse, "description": "会话不存在"},
    409: {"model": ErrorResponse, "description": "当前步骤不允许或数据版本冲突"},
    422: {"model": ErrorResponse, "description": "请求输入缺失或格式不正确"},
    503: {"model": ErrorResponse, "description": "Agent 服务暂时不可用"},
    500: {"model": ErrorResponse, "description": "系统内部错误"},
}

READ_ERROR_RESPONSES = {
    **UNAUTHORIZED_RESPONSE,
    404: {"model": ErrorResponse, "description": "会话不存在"},
    500: {"model": ErrorResponse, "description": "系统内部错误"},
}
