from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException


class AppError(Exception):
    """Domain error: maps to RFC 7807 problem+json."""

    status_code: int = 500
    type_url: str = "about:blank"
    title: str = "internal_error"

    def __init__(self, detail: str = "", **extra) -> None:
        super().__init__(detail)
        self.detail = detail
        self.extra = extra


class NotAuthenticated(AppError):
    status_code = 401
    title = "not_authenticated"


class NotAuthorized(AppError):
    status_code = 403
    title = "forbidden"


class NotFound(AppError):
    status_code = 404
    title = "not_found"


class Conflict(AppError):
    status_code = 409
    title = "conflict"


def _problem(status: int, title: str, detail: str, **extra) -> JSONResponse:
    body = {
        "type": "about:blank",
        "title": title,
        "status": status,
        "detail": detail,
        **extra,
    }
    return JSONResponse(
        status_code=status,
        media_type="application/problem+json",
        content=body,
    )


async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    return _problem(exc.status_code, exc.title, exc.detail, **exc.extra)


async def http_exception_handler(_: Request, exc: HTTPException) -> JSONResponse:
    return _problem(
        exc.status_code,
        "http_error",
        str(exc.detail) if exc.detail else "",
    )


async def validation_exception_handler(
    _: Request, exc: RequestValidationError
) -> JSONResponse:
    return _problem(
        422,
        "validation_error",
        "Request validation failed",
        errors=exc.errors(),
    )


async def unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
    return _problem(500, "internal_error", str(exc))
