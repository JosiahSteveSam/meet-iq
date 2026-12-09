from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile

from app.core.container import Container, get_container
from app.core.errors import AppError, ErrorCode
from app.schemas.audio import TranscriptDraft
from app.services.audio import AudioService

router = APIRouter(prefix="/audio", tags=["audio"])

ContainerDep = Annotated[Container, Depends(get_container)]


@router.post("/transcribe", response_model=TranscriptDraft)
def transcribe(
    container: ContainerDep,
    file: Annotated[UploadFile, File()],
    consent: Annotated[bool, Form()],
) -> TranscriptDraft:
    if not consent:
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            "Confirm that everyone recorded has agreed to transcription.",
            422,
            details={"field": "consent"},
        )
    # Read one byte past the limit so oversize files are detected without full reads.
    data = file.file.read(container.settings.audio_max_bytes + 1)
    return AudioService(container).transcribe(file.filename or "audio", data)
