from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from app.core.container import Container, get_container
from app.schemas.chat import ExchangeOut, MessageCreate, MessageOut, SessionCreate, SessionOut
from app.schemas.common import Page
from app.services.chat import ChatService

router = APIRouter(prefix="/chat/sessions", tags=["chat"])


def _service(container: Annotated[Container, Depends(get_container)]) -> ChatService:
    return ChatService(container)


ServiceDep = Annotated[ChatService, Depends(_service)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


@router.post("", response_model=SessionOut, status_code=201)
def create_session(body: SessionCreate, service: ServiceDep) -> SessionOut:
    ids = [str(mid) for mid in body.scope.meeting_ids]
    return service.create_session(body.title or None, body.scope.type, ids)


@router.get("", response_model=Page[SessionOut])
def list_sessions(service: ServiceDep, limit: Limit = 20, offset: Offset = 0) -> Page[SessionOut]:
    items, total = service.list_sessions(limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/{session_id}", response_model=SessionOut)
def get_session(session_id: str, service: ServiceDep) -> SessionOut:
    return service.get_session(session_id)


@router.get("/{session_id}/messages", response_model=Page[MessageOut])
def list_messages(
    session_id: str,
    service: ServiceDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Offset = 0,
) -> Page[MessageOut]:
    items, total = service.list_messages(session_id, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


# Sync handlers run in the threadpool: retrieval, embedding and the model call block.
@router.post("/{session_id}/messages", response_model=ExchangeOut)
def ask(session_id: str, body: MessageCreate, service: ServiceDep) -> ExchangeOut:
    return service.ask(session_id, str(body.client_message_id), body.content)


@router.delete("/{session_id}", status_code=204)
def delete_session(session_id: str, service: ServiceDep) -> Response:
    service.delete_session(session_id)
    return Response(status_code=204)
