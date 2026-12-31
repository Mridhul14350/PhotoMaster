"""FastAPI application factory with exact-origin CORS and shared-token auth."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from ..application import AgentApplication
from ..errors import AgentError
from ..protocol import DEV_ORIGIN, PRODUCTION_ORIGIN
from ..security import ConnectionToken
from .auth import bearer_token
from .routes import create_router


_ALLOWED_ORIGINS = {PRODUCTION_ORIGIN, DEV_ORIGIN}
_ALLOWED_METHODS = {"GET", "POST", "PUT"}
_ALLOWED_HEADERS = {"content-type", "authorization", "x-photo-filename"}


def _error_response(code: str, message: str, status: int) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message}},
    )


def _add_cors_headers(response: Response, request: Request, allowed_origin: str) -> Response:
    if request.headers.get("origin") == allowed_origin:
        response.headers["Access-Control-Allow-Origin"] = allowed_origin
        response.headers["Vary"] = "Origin"
    return response


def _preflight_headers(request: Request) -> list[str] | None:
    requested_method = request.headers.get("access-control-request-method", "")
    if requested_method not in _ALLOWED_METHODS:
        return None
    raw_headers = request.headers.get("access-control-request-headers", "")
    header_parts = raw_headers.split(",") if raw_headers else []
    if any(not header.strip() for header in header_parts):
        return None
    requested_headers = [header.strip().lower() for header in header_parts]
    if any(header not in _ALLOWED_HEADERS for header in requested_headers):
        return None
    return requested_headers


def create_app(
    application: AgentApplication,
    connection_token: ConnectionToken,
    allowed_origin: str = PRODUCTION_ORIGIN,
) -> FastAPI:
    if allowed_origin not in _ALLOWED_ORIGINS:
        raise ValueError("The Local API origin must be a supported PhotoMaster origin.")

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.include_router(create_router(application))

    @app.exception_handler(AgentError)
    async def agent_error_handler(request: Request, error: AgentError) -> Response:
        return _add_cors_headers(
            _error_response(error.code, error.message, error.status),
            request,
            allowed_origin,
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(request: Request, error: StarletteHTTPException) -> Response:
        code = "NOT_FOUND" if error.status_code == 404 else "HTTP_ERROR"
        message = "The requested API route was not found." if error.status_code == 404 else "The API request could not be completed."
        return _add_cors_headers(
            _error_response(code, message, error.status_code),
            request,
            allowed_origin,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, _: RequestValidationError) -> Response:
        return _add_cors_headers(
            _error_response("INVALID_REQUEST_BODY", "The API request is invalid.", 400),
            request,
            allowed_origin,
        )

    @app.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, _: Exception) -> Response:
        return _add_cors_headers(
            _error_response("INTERNAL_ERROR", "The local Print Agent could not complete the request.", 500),
            request,
            allowed_origin,
        )

    @app.middleware("http")
    async def exact_origin_auth(request: Request, call_next):
        origin = request.headers.get("origin")
        if origin != allowed_origin:
            return _error_response(
                "ORIGIN_NOT_ALLOWED",
                "The request origin is not allowed.",
                403,
            )

        if request.method == "OPTIONS":
            requested_headers = _preflight_headers(request)
            if requested_headers is None:
                return _error_response(
                    "CORS_PREFLIGHT_NOT_ALLOWED",
                    "The CORS preflight request is not allowed.",
                    403,
                )
            response = _add_cors_headers(Response(status_code=204), request, allowed_origin)
            response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT"
            response.headers["Access-Control-Allow-Headers"] = (
                "Content-Type, Authorization, X-Photo-Filename"
            )
            return response

        token = bearer_token(request.headers.get("authorization"))
        if not token or not connection_token.validate(token):
            return _add_cors_headers(
                _error_response(
                    "CONNECTION_TOKEN_INVALID",
                    "The Print Agent connection token is missing or invalid.",
                    401,
                ),
                request,
                allowed_origin,
            )

        response = await call_next(request)
        return _add_cors_headers(response, request, allowed_origin)

    return app
