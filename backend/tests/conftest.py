from collections.abc import Callable, Iterator
from contextlib import ExitStack
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.container import Container
from app.core.settings import Settings
from app.main import create_app


def make_settings(data_dir: Path, **overrides: Any) -> Settings:
    """Settings isolated from the developer's .env and real data directory."""
    return Settings(_env_file=None, data_dir=data_dir, llm_api_key=None, **overrides)


@pytest.fixture
def make_client(tmp_path: Path) -> Iterator[Callable[..., TestClient]]:
    """Build a TestClient around a test container; lifespan runs inside the fixture scope."""
    with ExitStack() as stack:

        def _make(llm: Any = None, **settings_overrides: Any) -> TestClient:
            settings = make_settings(tmp_path / "data", **settings_overrides)
            container = Container(settings=settings, llm=llm)
            app = create_app(settings, lambda _settings: container)
            return stack.enter_context(TestClient(app))

        yield _make
