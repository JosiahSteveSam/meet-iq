from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.core.container import Container, get_container

router = APIRouter(tags=["system"])

ContainerDep = Annotated[Container, Depends(get_container)]


class HealthOut(BaseModel):
    status: Literal["ok", "degraded", "unavailable"]
    components: dict[str, str]


class FeaturesOut(BaseModel):
    audio: bool
    audio_upload: bool
    retrieval_inspector: bool


class LlmOut(BaseModel):
    configured: bool
    model: str


class LimitsOut(BaseModel):
    transcript_max_bytes: int
    max_files: int
    question_max_chars: int
    selected_meetings_max: int


class ConfigOut(BaseModel):
    features: FeaturesOut
    llm: LlmOut
    limits: LimitsOut
    language: Literal["en"]


@router.get("/health", response_model=HealthOut)
def health(container: ContainerDep) -> JSONResponse:
    database_ok = container.database_available()
    vectors_ok = container.vector_store.is_available()
    components = {
        "database": "ok" if database_ok else "unavailable",
        "vector_store": "ok" if vectors_ok else "unavailable",
        # Embedding models load during startup; a running app always has them.
        "embeddings": "ready",
        "llm": "configured" if container.llm is not None else "not_configured",
        "transcription": "disabled",
    }
    if not (database_ok and vectors_ok):
        status = "unavailable"
    elif container.llm is None:
        status = "degraded"
    else:
        status = "ok"
    body = HealthOut(status=status, components=components)
    return JSONResponse(body.model_dump(), status_code=503 if status == "unavailable" else 200)


@router.get("/config", response_model=ConfigOut)
def config(container: ContainerDep) -> ConfigOut:
    settings = container.settings
    return ConfigOut(
        # Audio is reported off until the audio extension is implemented (plan Task 18).
        features=FeaturesOut(
            audio=False, audio_upload=False, retrieval_inspector=settings.debug_retrieval
        ),
        llm=LlmOut(configured=container.llm is not None, model=settings.llm_model),
        limits=LimitsOut(
            transcript_max_bytes=settings.upload_max_bytes,
            max_files=settings.upload_max_files,
            question_max_chars=settings.question_max_chars,
            selected_meetings_max=settings.selected_meetings_max,
        ),
        language="en",
    )
