from typing import Any

from pydantic import BaseModel


class ErrorBody(BaseModel):
    code: str
    message: str
    retryable: bool
    details: dict[str, Any]


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int
