from dataclasses import dataclass
from typing import Any

from fastapi import Request
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import make_engine, run_migrations
from app.core.settings import Settings


@dataclass
class Container:
    """Composition root: every long-lived dependency the services need."""

    settings: Settings
    engine: Engine
    session_factory: sessionmaker[Session]
    # Typed as Any until the LLM provider protocol lands (plan Task 10).
    llm: Any | None = None

    def close(self) -> None:
        self.engine.dispose()


def open_database(settings: Settings) -> tuple[Engine, sessionmaker[Session]]:
    assert settings.database_url is not None  # Settings always derives one
    run_migrations(settings.database_url)
    engine = make_engine(settings.database_url)
    return engine, sessionmaker(engine, expire_on_commit=False)


def build_container(settings: Settings) -> Container:
    engine, session_factory = open_database(settings)
    return Container(settings=settings, engine=engine, session_factory=session_factory)


def get_container(request: Request) -> Container:
    return request.app.state.container
