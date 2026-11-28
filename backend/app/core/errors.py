"""Typed application errors, rendered as {"error": {"code", "message"}} by the API."""
from __future__ import annotations


class AppError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, message: str, *, code: str | None = None, status_code: int | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        if status_code:
            self.status_code = status_code


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ValidationFailed(AppError):
    status_code = 422
    code = "invalid_input"


class ModelUnavailableError(AppError):
    """A required local model/runtime is missing or unreachable."""

    status_code = 503
    code = "model_unavailable"

    def __init__(self, model: str, message: str):
        super().__init__(message)
        self.model = model


class LLMUnavailableError(ModelUnavailableError):
    code = "llm_unavailable"


class NotReadyError(AppError):
    status_code = 409
    code = "image_not_ready"
