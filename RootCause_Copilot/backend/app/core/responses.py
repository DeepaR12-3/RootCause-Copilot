"""Consistent API envelope: every response is {"data": ..., "error": ...}."""
import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


def ok(data: Any = None) -> dict:
    return {"data": jsonable_encoder(data), "error": None}


def _error(status_code: int, code: str, message: str, details: Any = None) -> JSONResponse:
    body = {"data": None, "error": {"code": code, "message": message, "details": details}}
    return JSONResponse(status_code=status_code, content=jsonable_encoder(body))


class UpstreamUnavailable(Exception):
    """A dependency (Prometheus, supervisor, Kubernetes, Ollama) could not be reached."""

    def __init__(self, source: str, message: str) -> None:
        super().__init__(message)
        self.source = source


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        response = _error(exc.status_code, f"http_{exc.status_code}", str(exc.detail))
        if exc.headers:
            response.headers.update(exc.headers)
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        details = [{"loc": e["loc"], "msg": e["msg"]} for e in exc.errors()]
        return _error(422, "validation_error", "Invalid request", details)

    @app.exception_handler(UpstreamUnavailable)
    async def upstream_error(_: Request, exc: UpstreamUnavailable) -> JSONResponse:
        return _error(503, "upstream_unavailable", f"{exc.source}: {exc}")

    @app.exception_handler(Exception)
    async def unexpected_error(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error", exc_info=exc)
        return _error(500, "internal_error", "Internal server error")
