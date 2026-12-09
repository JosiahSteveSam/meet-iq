from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.container import Container, get_container
from app.schemas.insights import InsightOut
from app.services.insights import InsightsService

router = APIRouter(prefix="/meetings", tags=["insights"])


def _service(container: Annotated[Container, Depends(get_container)]) -> InsightsService:
    return InsightsService(container)


ServiceDep = Annotated[InsightsService, Depends(_service)]


@router.get("/{meeting_id}/insights", response_model=InsightOut)
def get_insights(meeting_id: str, service: ServiceDep) -> InsightOut:
    return service.get(meeting_id)


@router.post("/{meeting_id}/insights/generate", response_model=InsightOut)
def generate_insights(meeting_id: str, service: ServiceDep) -> InsightOut:
    return service.generate(meeting_id)
