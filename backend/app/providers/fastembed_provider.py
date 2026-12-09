"""Local ONNX embeddings via FastEmbed. Models download once into the configured cache dir."""

from collections.abc import Callable
from pathlib import Path

from fastembed import SparseTextEmbedding, TextEmbedding
from huggingface_hub import hf_hub_download
from tokenizers import Tokenizer

from app.providers.base import SparseVector


class FastEmbedDense:
    def __init__(self, model_name: str, cache_dir: Path) -> None:
        self._model = TextEmbedding(model_name=model_name, cache_dir=str(cache_dir))
        self.dim = len(next(iter(self._model.embed(["dimension probe"]))))

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self._model.embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        return next(iter(self._model.query_embed(text))).tolist()


class FastEmbedSparse:
    def __init__(self, model_name: str, cache_dir: Path) -> None:
        self._model = SparseTextEmbedding(model_name=model_name, cache_dir=str(cache_dir))

    def embed_documents(self, texts: list[str]) -> list[SparseVector]:
        return [
            SparseVector(indices=e.indices.tolist(), values=e.values.tolist())
            for e in self._model.embed(texts)
        ]

    def embed_query(self, text: str) -> SparseVector:
        e = next(iter(self._model.query_embed(text)))
        return SparseVector(indices=e.indices.tolist(), values=e.values.tolist())


def make_token_counter(model_name: str, cache_dir: Path) -> Callable[[str], int]:
    """Count tokens exactly as the embedding model sees them, special tokens included."""
    tokenizer = Tokenizer.from_file(
        hf_hub_download(model_name, "tokenizer.json", cache_dir=str(cache_dir / "tokenizers"))
    )
    tokenizer.no_truncation()
    tokenizer.no_padding()
    return lambda text: len(tokenizer.encode(text).ids)
