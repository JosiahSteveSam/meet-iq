from dataclasses import dataclass
from typing import Any

from fastapi import Request

from app.core.settings import Settings


@dataclass
class Container:
    """Composition root: every long-lived dependency the services need."""

    settings: Settings
    # Typed as Any until the LLM provider protocol lands (plan Task 10).
    llm: Any | None = None

    def close(self) -> None:
        """Release owned resources. Nothing to release yet."""


def build_container(settings: Settings) -> Container:
    return Container(settings=settings)


def get_container(request: Request) -> Container:
    return request.app.state.container
