"""Part C - answers: every tool returns the same shape, for success and for failure."""

import functools
import inspect
import logging
from collections.abc import Callable
from enum import StrEnum
from typing import Any

from pydantic import ValidationError

log = logging.getLogger("hireflow")


class ErrorCode(StrEnum):
    """Every problem that a tool can report. The model reads the code and decides what to do."""

    ALREADY_APPLIED = "ALREADY_APPLIED"
    APPLICATION_NOT_FOUND = "APPLICATION_NOT_FOUND"
    BLANKS_LEFT = "BLANKS_LEFT"
    COMPANY_NOT_FOUND = "COMPANY_NOT_FOUND"
    DUPLICATE_COMPANY = "DUPLICATE_COMPANY"
    DUPLICATE_JOB = "DUPLICATE_JOB"
    FILE_NOT_FOUND = "FILE_NOT_FOUND"
    HAS_APPLICATIONS = "HAS_APPLICATIONS"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    INVALID_INPUT = "INVALID_INPUT"
    JOB_NOT_FOUND = "JOB_NOT_FOUND"
    KIT_NOT_FOUND = "KIT_NOT_FOUND"
    NO_MASTER_CV = "NO_MASTER_CV"
    PAGE_NOT_STARTED = "PAGE_NOT_STARTED"
    SAME_STATUS = "SAME_STATUS"
    SCAN_RUNNING = "SCAN_RUNNING"


class AppError(Exception):
    """An expected problem, with a hint that helps the model fix it."""

    def __init__(self, code: ErrorCode, message: str, hint: str) -> None:
        super().__init__(message)
        self.code, self.message, self.hint = code, message, hint


def failure(code: ErrorCode, message: str, hint: str) -> dict:
    return {"ok": False, "error": {"code": code.value, "message": message, "hint": hint}}


def explain(tool: str, error: Exception) -> dict:
    """Any exception -> a structured error."""
    if isinstance(error, AppError):
        return failure(error.code, error.message, error.hint)
    if isinstance(error, ValidationError):
        details = "; ".join(f"{e['loc'][0]}: {e['msg']}" for e in error.errors())
        return failure(ErrorCode.INVALID_INPUT, details, "Fix the listed fields and try again.")
    # Only the error type is logged, never personal data.
    log.error("%s failed: %s", tool, type(error).__name__)
    return failure(ErrorCode.INTERNAL_ERROR, "Unexpected server error.", "Try again or check the server log.")


def structured(func: Callable[..., Any]) -> Callable[..., Any]:
    """Wrap a tool: a result becomes {ok: true}, an exception becomes {ok: false}."""

    if inspect.iscoroutinefunction(func):
        @functools.wraps(func)
        async def wait(*args: Any, **kwargs: Any) -> dict:
            try:
                return {"ok": True, "data": await func(*args, **kwargs)}
            except Exception as error:
                return explain(func.__name__, error)
        return wait

    @functools.wraps(func)
    def run(*args: Any, **kwargs: Any) -> dict:
        try:
            return {"ok": True, "data": func(*args, **kwargs)}
        except Exception as error:
            return explain(func.__name__, error)
    return run
