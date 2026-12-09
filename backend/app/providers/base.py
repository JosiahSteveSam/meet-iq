"""Application-owned provider contracts (Technical Design §4). No SDK types cross this boundary."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class SparseVector:
    indices: list[int]
    values: list[float]


class DenseEmbedder(Protocol):
    dim: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class SparseEmbedder(Protocol):
    def embed_documents(self, texts: list[str]) -> list[SparseVector]: ...

    def embed_query(self, text: str) -> SparseVector: ...


@dataclass(frozen=True)
class LLMResult:
    content: str
    model_id: str
    input_tokens: int | None
    output_tokens: int | None


class LLMProvider(Protocol):
    model_id: str

    def generate(
        self, messages: list[dict[str, str]], max_tokens: int, json_mode: bool = True
    ) -> LLMResult: ...


@dataclass(frozen=True)
class TranscriptionSegment:
    start_ms: int
    end_ms: int
    text: str


@dataclass(frozen=True)
class TranscriptionResult:
    language: str | None
    duration_ms: int | None
    segments: list[TranscriptionSegment]


class Transcriber(Protocol):
    def transcribe(self, path: Path, filename: str) -> TranscriptionResult: ...
