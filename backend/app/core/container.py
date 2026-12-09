import logging
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Request
from qdrant_client import QdrantClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import make_engine, run_migrations
from app.core.settings import Settings
from app.providers.base import DenseEmbedder, LLMProvider, SparseEmbedder, Transcriber
from app.repositories.vector_store import VectorStore


@dataclass
class Container:
    """Composition root: every long-lived dependency the services need."""

    settings: Settings
    engine: Engine
    session_factory: sessionmaker[Session]
    vector_store: VectorStore
    dense: DenseEmbedder
    sparse: SparseEmbedder
    count_tokens: Callable[[str], int]
    # None when no LLM key is configured: chat and insights report PROVIDER_NOT_CONFIGURED.
    llm: LLMProvider | None = None
    # None unless AUDIO_ENABLED and a provider key are set.
    transcriber: Transcriber | None = None

    def database_available(self) -> bool:
        try:
            with self.session_factory() as session:
                session.execute(text("SELECT 1"))
        except Exception:  # health probe: failure is reported as "unavailable" and logged
            logging.getLogger("meetiq.db").warning("database unavailable", exc_info=True)
            return False
        return True

    def close(self) -> None:
        self.vector_store.client.close()
        self.engine.dispose()


def open_database(settings: Settings) -> tuple[Engine, sessionmaker[Session]]:
    assert settings.database_url is not None  # Settings always derives one
    run_migrations(settings.database_url)
    engine = make_engine(settings.database_url)
    return engine, sessionmaker(engine, expire_on_commit=False)


def build_container(settings: Settings) -> Container:
    # Imported here so tests that build their own container never load ONNX runtimes.
    from app.providers.fastembed_provider import (
        FastEmbedDense,
        FastEmbedSparse,
        make_token_counter,
    )

    assert settings.qdrant_path is not None and settings.embedding_cache_dir is not None
    engine, session_factory = open_database(settings)
    dense = FastEmbedDense(settings.embedding_model, settings.embedding_cache_dir)
    sparse = FastEmbedSparse(settings.sparse_model, settings.embedding_cache_dir)
    count_tokens = make_token_counter(settings.embedding_model, settings.embedding_cache_dir)
    settings.qdrant_path.mkdir(parents=True, exist_ok=True)
    vector_store = VectorStore(
        QdrantClient(path=str(settings.qdrant_path)), settings.qdrant_collection, dense.dim
    )
    vector_store.ensure_collection()
    return Container(
        settings=settings,
        engine=engine,
        session_factory=session_factory,
        vector_store=vector_store,
        dense=dense,
        sparse=sparse,
        count_tokens=count_tokens,
        llm=build_llm(settings),
        transcriber=build_transcriber(settings),
    )


def build_llm(settings: Settings) -> LLMProvider | None:
    if settings.llm_api_key is None:
        return None
    from app.providers.llm import OpenAICompatibleLLM

    return OpenAICompatibleLLM(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key.get_secret_value(),
        model=settings.llm_model,
        timeout_s=settings.llm_timeout_seconds,
        reasoning_effort=settings.llm_reasoning_effort,
    )


def build_transcriber(settings: Settings) -> Transcriber | None:
    key = settings.effective_transcription_key
    if not settings.audio_enabled or key is None:
        return None
    from app.providers.transcription import OpenAICompatibleTranscriber

    return OpenAICompatibleTranscriber(
        base_url=settings.transcription_base_url,
        api_key=key.get_secret_value(),
        model=settings.transcription_model,
        timeout_s=settings.transcription_timeout_seconds,
    )


def get_container(request: Request) -> Container:
    return request.app.state.container
