"""Structured generation with exactly one bounded repair attempt (Tech Design §6.5)."""

from collections.abc import Callable

from app.core.errors import AppError, ErrorCode
from app.providers.base import LLMProvider, LLMResult


def generate_validated[T](
    llm: LLMProvider,
    messages: list[dict[str, str]],
    max_tokens: int,
    validate: Callable[[str], T],
) -> tuple[T, LLMResult]:
    """Generate, validate, and on a ValueError ask the model once to correct its output."""
    result = llm.generate(messages, max_tokens)
    try:
        return validate(result.content), result
    except ValueError as exc:
        repair = [
            *messages,
            {"role": "assistant", "content": result.content},
            {
                "role": "user",
                "content": f"Your previous output was invalid: {exc}. Return only corrected JSON.",
            },
        ]
    result = llm.generate(repair, max_tokens)
    try:
        return validate(result.content), result
    except ValueError:
        raise AppError(
            ErrorCode.INVALID_MODEL_OUTPUT,
            "The model did not return a valid grounded answer. Please try again.",
            502,
            retryable=True,
        ) from None
