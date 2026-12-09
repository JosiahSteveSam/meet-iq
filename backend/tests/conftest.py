from collections.abc import Callable, Iterator
from contextlib import ExitStack
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient

from app.core.container import Container, open_database
from app.core.settings import Settings
from app.main import create_app
from app.repositories.vector_store import VectorStore
from tests.fakes import FakeDense, FakeSparse, count_words


def make_settings(data_dir: Path, **overrides: Any) -> Settings:
    """Settings isolated from the developer's .env and real data directory."""
    base = {
        "_env_file": None,
        "data_dir": data_dir,
        "llm_api_key": None,
        "transcription_api_key": None,
    }
    return Settings(**{**base, **overrides})


def make_container(settings: Settings, llm: Any = None) -> Container:
    engine, session_factory = open_database(settings)
    dense = FakeDense()
    vector_store = VectorStore(QdrantClient(":memory:"), settings.qdrant_collection, dense.dim)
    vector_store.ensure_collection()
    return Container(
        settings=settings,
        engine=engine,
        session_factory=session_factory,
        vector_store=vector_store,
        dense=dense,
        sparse=FakeSparse(),
        count_tokens=count_words,
        llm=llm,
    )


@pytest.fixture
def make_client(tmp_path: Path) -> Iterator[Callable[..., TestClient]]:
    """Build a TestClient around a test container; lifespan runs inside the fixture scope."""
    with ExitStack() as stack:
        counter = iter(range(1000))

        def _make(llm: Any = None, **settings_overrides: Any) -> TestClient:
            settings = make_settings(tmp_path / f"data{next(counter)}", **settings_overrides)
            container = make_container(settings, llm)
            app = create_app(settings, lambda _settings: container)
            return stack.enter_context(TestClient(app))

        yield _make


@pytest.fixture
def container(tmp_path: Path) -> Container:
    return make_container(make_settings(tmp_path / "data"))


@pytest.fixture
def client(container: Container) -> Iterator[TestClient]:
    app = create_app(container.settings, lambda _settings: container)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def fake_llm(container: Container):
    """A scripted LLM installed into the shared test container (rewrite + cite-first replies)."""
    from tests.fakes import FakeLLM, auto_reply

    llm = FakeLLM([auto_reply] * 50)
    container.llm = llm
    return llm
