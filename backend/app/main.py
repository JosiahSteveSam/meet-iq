from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import chat, insights, meetings, system
from app.core.container import Container, build_container
from app.core.errors import install_error_handlers
from app.core.logging import configure_logging, install_request_context
from app.core.settings import Settings
from app.services.recovery import recover_interrupted

API_PREFIX = "/api/v1"


def create_app(
    settings: Settings,
    container_factory: Callable[[Settings], Container] = build_container,
) -> FastAPI:
    """Build the API.

    The container is created in the lifespan so it owns resource startup and shutdown.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        container = container_factory(settings)
        app.state.container = container
        recover_interrupted(container)
        try:
            yield
        finally:
            container.close()

    configure_logging()
    app = FastAPI(title="MeetIQ API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )
    install_request_context(app)
    install_error_handlers(app)
    app.include_router(system.router, prefix=API_PREFIX)
    app.include_router(meetings.router, prefix=API_PREFIX)
    app.include_router(insights.router, prefix=API_PREFIX)
    app.include_router(chat.router, prefix=API_PREFIX)
    return app


def create_default_app() -> FastAPI:
    """Entry point for `uvicorn app.main:create_default_app --factory`."""
    return create_app(Settings())
