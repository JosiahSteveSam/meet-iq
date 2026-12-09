from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile
from pydantic import TypeAdapter, ValidationError

from app.core.container import Container, get_container
from app.core.errors import AppError, ErrorCode
from app.schemas.audio import DraftMeetingIn
from app.schemas.common import Page
from app.schemas.meetings import (
    DemoResult,
    LifecycleOut,
    MeetingOut,
    TurnOut,
    UploadMetadata,
    UploadResult,
)
from app.services.audio import require_audio
from app.services.meetings import MeetingService, UploadInput

router = APIRouter(prefix="/meetings", tags=["meetings"])

ContainerDep = Annotated[Container, Depends(get_container)]
_METADATA = TypeAdapter(list[UploadMetadata])


def _service(container: ContainerDep) -> MeetingService:
    return MeetingService(container)


ServiceDep = Annotated[MeetingService, Depends(_service)]


@router.get("", response_model=Page[MeetingOut | LifecycleOut])
def list_meetings(
    service: ServiceDep,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[MeetingOut | LifecycleOut]:
    items, total = service.list_meetings(q, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.post("", response_model=MeetingOut | LifecycleOut, status_code=201)
def save_draft(
    service: ServiceDep, container: ContainerDep, draft: DraftMeetingIn
) -> MeetingOut | LifecycleOut:
    """Audio extension: save a reviewed transcription draft as a meeting."""
    require_audio(container)
    return service.create_from_draft(draft)


@router.post("/upload", response_model=UploadResult)
def upload_meetings(
    service: ServiceDep,
    container: ContainerDep,
    files: Annotated[list[UploadFile], File()],
    metadata: Annotated[str | None, Form()] = None,
) -> UploadResult:
    settings = container.settings
    if not 1 <= len(files) <= settings.upload_max_files:
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            f"Upload between 1 and {settings.upload_max_files} files.",
            422,
            details={"max_files": settings.upload_max_files},
        )
    entries = _parse_metadata(metadata, len(files))
    inputs = [
        UploadInput(
            filename=f.filename or "transcript.txt",
            # Read one byte past the limit so oversize files are detected without full reads.
            data=f.file.read(settings.upload_max_bytes + 1),
            title=meta.title,
            meeting_date=meta.meeting_date,
        )
        for f, meta in zip(files, entries, strict=True)
    ]
    return UploadResult(items=service.import_uploads(inputs))


@router.post("/demo", response_model=DemoResult)
def load_demo(service: ServiceDep) -> DemoResult:
    return DemoResult(items=service.load_demo())


def _parse_metadata(raw: str | None, count: int) -> list[UploadMetadata]:
    if raw is None or not raw.strip():
        return [UploadMetadata() for _ in range(count)]
    try:
        entries = _METADATA.validate_json(raw)
    except ValidationError as exc:
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            "metadata must be a JSON array of {title?, meeting_date?} objects.",
            422,
            details={"errors": [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]},
        ) from exc
    if len(entries) != count:
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            "metadata must contain one entry per file.",
            422,
            details={"files": count, "metadata": len(entries)},
        )
    return entries


@router.get("/{meeting_id}", response_model=MeetingOut | LifecycleOut)
def get_meeting(meeting_id: str, service: ServiceDep) -> MeetingOut | LifecycleOut:
    return service.get(meeting_id)


@router.post("/{meeting_id}/retry", response_model=MeetingOut | LifecycleOut)
def retry_meeting(meeting_id: str, service: ServiceDep) -> MeetingOut | LifecycleOut:
    return service.retry(meeting_id)


@router.delete("/{meeting_id}", status_code=204, response_class=Response)
def delete_meeting(meeting_id: str, service: ServiceDep) -> Response:
    service.delete(meeting_id)
    return Response(status_code=204)


@router.get("/{meeting_id}/transcript", response_model=Page[TurnOut])
def get_transcript(
    meeting_id: str,
    service: ServiceDep,
    limit: Annotated[int, Query(ge=1, le=1000)] = 1000,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[TurnOut]:
    items, total = service.transcript(meeting_id, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)
