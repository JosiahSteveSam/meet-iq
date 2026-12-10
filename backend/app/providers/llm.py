"""OpenAI-compatible chat adapter (OpenAI by default). The only module that touches the SDK.

Provider errors are mapped to safe application errors: the provider's response body and the API
key never reach error messages or logs.
"""

import logging
from typing import Any, Literal

import httpx
import openai

from app.core.errors import AppError, ErrorCode
from app.providers.base import LLMResult

logger = logging.getLogger("meetiq.llm")

ReasoningEffort = Literal["low", "medium", "high"]


class OpenAICompatibleLLM:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout_s: float,
        *,
        reasoning_effort: ReasoningEffort | None = None,
        max_retries: int = 1,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.model_id = model
        self._reasoning_effort = reasoning_effort
        self._client = openai.OpenAI(
            base_url=base_url,
            api_key=api_key,
            timeout=timeout_s,
            max_retries=max_retries,
            http_client=http_client,
        )

    def generate(
        self, messages: list[dict[str, str]], max_tokens: int, json_mode: bool = True
    ) -> LLMResult:
        kwargs: dict[str, Any] = {
            "model": self.model_id,
            "messages": messages,
            "max_completion_tokens": max_tokens,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        if self._reasoning_effort is not None:
            kwargs["reasoning_effort"] = self._reasoning_effort
        try:
            response = self._client.chat.completions.create(**kwargs)
        except openai.APIError as exc:
            raise map_provider_error(exc) from None
        choice = response.choices[0] if response.choices else None
        content = choice.message.content if choice is not None else None
        if not content:
            raise AppError(
                ErrorCode.INVALID_MODEL_OUTPUT,
                "The model returned an empty response.",
                502,
                retryable=True,
            )
        usage = response.usage
        return LLMResult(
            content=content,
            model_id=response.model or self.model_id,
            input_tokens=usage.prompt_tokens if usage else None,
            output_tokens=usage.completion_tokens if usage else None,
        )


def map_provider_error(exc: openai.APIError, provider: str = "language model provider") -> AppError:
    """Map an SDK error to a safe AppError; `provider` names the service in the message."""
    status = getattr(exc, "status_code", None)
    # Log the class and status only: the provider body may echo prompt content.
    logger.warning("provider error", extra={"error_type": type(exc).__name__, "status": status})
    if isinstance(exc, openai.AuthenticationError | openai.PermissionDeniedError):
        return AppError(
            ErrorCode.PROVIDER_AUTH_FAILED,
            f"The {provider} rejected the configured credentials.",
            503,
        )
    if isinstance(exc, openai.RateLimitError):
        return AppError(
            ErrorCode.PROVIDER_RATE_LIMITED,
            f"The {provider} is rate limiting requests. Try again shortly.",
            429,
            retryable=True,
        )
    if isinstance(exc, openai.APITimeoutError):
        return AppError(
            ErrorCode.PROVIDER_TIMEOUT,
            f"The {provider} did not respond in time.",
            504,
            retryable=True,
        )
    return AppError(
        ErrorCode.PROVIDER_ERROR,
        f"The {provider} returned an error.",
        502,
        retryable=True,
    )
