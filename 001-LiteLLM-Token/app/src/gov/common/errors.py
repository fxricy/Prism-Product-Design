"""统一错误模型：数据面与管理面同构（架构说明 7.1 / 7.3 / 附录 B）。"""

from __future__ import annotations

from typing import Any

from fastapi.responses import JSONResponse


class GovError(Exception):
    http_status: int = 400
    code: str = "invalid_request"
    type: str = "invalid_request_error"
    message: str = "请求不合法"

    def __init__(self, message: str | None = None, **extra: Any) -> None:
        self.message = message or self.message
        self.extra = {k: v for k, v in extra.items() if v is not None}
        super().__init__(self.message)

    def body(self, request_id: str | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "code": self.code,
            "message": self.message,
            "type": self.type,
            "param": self.extra.pop("param", None),
            "request_id": request_id,
        }
        payload.update(self.extra)
        return {"error": payload}

    def response(self, request_id: str | None = None, headers: dict[str, str] | None = None) -> JSONResponse:
        resp = JSONResponse(status_code=self.http_status, content=self.body(request_id))
        if request_id:
            resp.headers["X-Request-Id"] = request_id
        resp.headers.setdefault("X-DLP-Result", "pass")
        for key, value in (headers or {}).items():
            resp.headers[key] = value
        return resp


class InvalidRequest(GovError):
    http_status, code, type = 400, "invalid_request", "invalid_request_error"
    message = "请求参数不合法"


class PayloadTooLarge(GovError):
    http_status, code, type = 413, "payload_too_large", "invalid_request_error"
    message = "请求体超过上限"


class InvalidKey(GovError):
    http_status, code, type = 401, "invalid_key", "authentication_error"
    message = "私钥无效、已停用或已过期"


class ModelNotAllowed(GovError):
    http_status, code, type = 403, "model_not_allowed", "permission_error"
    message = "该私钥无权调用此模型"


class BlockListed(GovError):
    http_status, code, type = 403, "blocklisted", "permission_error"
    message = "命中黑名单，请求已阻断"


class SessionBanned(GovError):
    http_status, code, type = 403, "session_banned", "permission_error"
    message = "会话封禁中"


class DlpBlocked(GovError):
    http_status, code, type = 403, "dlp_blocked", "content_filter"
    message = "请求命中内容规则，已阻断"


class BehaviorBlocked(GovError):
    http_status, code, type = 403, "behavior_blocked", "content_filter"
    message = "请求命中行为规则，已阻断"


class QuotaKey(GovError):
    http_status, code, type = 429, "quota_key", "insufficient_quota"
    message = "私钥本月配额已用尽，请续期或提额"


class QuotaDept(GovError):
    http_status, code, type = 429, "quota_dept", "insufficient_quota"
    message = "所属部门本月总额已用尽，请联系管理员调整部门总额"


class RateLimited(GovError):
    http_status, code, type = 429, "rate_limited", "rate_limit_error"
    message = "请求过于频繁，请稍后重试"


class UpstreamError(GovError):
    http_status, code, type = 502, "upstream_error", "upstream_error"
    message = "上游模型服务异常"


class InternalError(GovError):
    http_status, code, type = 500, "internal_error", "internal_error"
    message = "系统内部异常"


class Unauthenticated(GovError):
    http_status, code, type = 401, "unauthenticated", "authentication_error"
    message = "登录状态已失效，请重新登录"


class Forbidden(GovError):
    http_status, code, type = 403, "forbidden", "permission_error"
    message = "无权执行该操作"


class NotFound(GovError):
    http_status, code, type = 404, "not_found", "invalid_request_error"
    message = "对象不存在"


class Conflict(GovError):
    http_status, code, type = 409, "conflict", "invalid_request_error"
    message = "数据已被修改，请刷新后重试"


class DuplicateImport(GovError):
    http_status, code, type = 409, "duplicate_import", "invalid_request_error"
    message = "相同文件已导入过，如需重导请显式确认"


class ValidationFailed(GovError):
    http_status, code, type = 422, "validation_failed", "invalid_request_error"
    message = "字段校验未通过"
