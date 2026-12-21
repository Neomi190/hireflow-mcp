"""Part C - answers: every tool returns the same shape, for success and for failure."""

import functools
import logging

from pydantic import ValidationError

log = logging.getLogger("hireflow")


class AppError(Exception):
    """An expected problem, with a hint that helps the model fix it."""

    def __init__(self, code: str, message: str, hint: str):
        super().__init__(message)
        self.code, self.message, self.hint = code, message, hint


def failure(code: str, message: str, hint: str) -> dict:
    return {"ok": False, "error": {"code": code, "message": message, "hint": hint}}


def structured(func):
    """Wrap a tool: a result becomes {ok: true}, an exception becomes {ok: false}."""

    @functools.wraps(func)
    def wrapper(*args, **kwargs) -> dict:
        try:
            return {"ok": True, "data": func(*args, **kwargs)}
        except AppError as error:
            return failure(error.code, error.message, error.hint)
        except ValidationError as error:
            details = "; ".join(f"{e['loc'][0]}: {e['msg']}" for e in error.errors())
            return failure("INVALID_INPUT", details, "Fix the listed fields and try again.")
        except Exception as error:
            # Only the error type is logged, never personal data.
            log.error("%s failed: %s", func.__name__, type(error).__name__)
            return failure("INTERNAL_ERROR", "Unexpected server error.", "Try again or check the server log.")

    return wrapper
