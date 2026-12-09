import logging
from enum import StrEnum
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("meetiq.errors")


class ErrorCode(StrEnum):
    """API Contract §8 error catalog."""

    MALFORMED_REQUEST = "MALFORMED_REQUEST"
    NOT_FOUND = "NOT_FOUND"
    RESOURCE_BUSY = "RESOURCE_BUSY"
    INVALID_STATE = "INVALID_STATE"
    MESSAGE_ID_CONFLICT = "MESSAGE_ID_CONFLICT"
    SOURCE_CHANGED = "SOURCE_CHANGED"
    PAYLOAD_TOO_LARGE = "PAYLOAD_TOO_LARGE"
    UNSUPPORTED_MEDIA = "UNSUPPORTED_MEDIA"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    INVALID_TRANSCRIPT = "INVALID_TRANSCRIPT"
    NO_SPEECH = "NO_SPEECH"
    PROVIDER_RATE_LIMITED = "PROVIDER_RATE_LIMITED"
    INVALID_MODEL_OUTPUT = "INVALID_MODEL_OUTPUT"
    PROVIDER_ERROR = "PROVIDER_ERROR"
    PROVIDER_NOT_CONFIGURED = "PROVIDER_NOT_CONFIGURED"
    PROVIDER_AUTH_FAILED = "PROVIDER_AUTH_FAILED"
    FEATURE_DISABLED = "FEATURE_DISABLED"
    INDEX_FAILED = "INDEX_FAILED"
    DELETE_FAILED = "DELETE_FAILED"
    STORAGE_UNAVAILABLE = "STORAGE_UNAVAILABLE"
    PROVIDER_TIMEOUT = "PROVIDER_TIMEOUT"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class AppError(Exception):
    """An expected failure with a safe, client-facing message."""

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        status: int,
        *,
        retryable: bool = False,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.retryable = retryable
        self.details = details or {}

    def body(self) -> dict[str, Any]:
        return {
            "code": self.code.value,
            "message": self.message,
            "retryable": self.retryable,
            "details": self.details,
        }


_HTTP_STATUS_CODES = {
    404: ErrorCode.NOT_FOUND,
    413: ErrorCode.PAYLOAD_TOO_LARGE,
    415: ErrorCode.UNSUPPORTED_MEDIA,
}


def error_response(request: Request, error: AppError) -> JSONResponse:
    request_id = getattr(request.state, "request_id", "-")
    return JSONResponse(
        status_code=error.status,
        content={"error": error.body(), "request_id": request_id},
        headers={"X-Request-ID": request_id},
    )


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        return error_response(request, exc)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        if exc.status_code >= 500:
            code = ErrorCode.INTERNAL_ERROR
        else:
            code = _HTTP_STATUS_CODES.get(exc.status_code, ErrorCode.MALFORMED_REQUEST)
        message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return error_response(request, AppError(code, message, exc.status_code))

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Field locations and messages only: echoing "input" could leak transcript content.
        errors = [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
        error = AppError(
            ErrorCode.VALIDATION_ERROR,
            "Request validation failed.",
            422,
            details={"errors": errors},
        )
        return error_response(request, error)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled error", extra={"error_type": type(exc).__name__})
        error = AppError(ErrorCode.INTERNAL_ERROR, "An unexpected error occurred.", 500)
        return error_response(request, error)
