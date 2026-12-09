"""Startup recovery (Tech Design §8): work interrupted by a crash becomes a retryable failure."""

import logging

from sqlalchemy import update

from app.core.container import Container
from app.core.errors import ErrorCode
from app.models.tables import Meeting, MeetingInsight, utc_now

logger = logging.getLogger("meetiq.recovery")


def recover_interrupted(container: Container) -> None:
    """Run before serving requests: no indexing or generation can be in flight yet."""
    with container.session_factory.begin() as session:
        meetings = session.execute(
            update(Meeting)
            .where(Meeting.status == "indexing")
            .values(status="failed", error_code=ErrorCode.INDEX_FAILED.value, updated_at=utc_now())
        ).rowcount
        insights = session.execute(
            update(MeetingInsight)
            .where(MeetingInsight.status == "generating")
            .values(
                status="failed", error_code=ErrorCode.INTERNAL_ERROR.value, updated_at=utc_now()
            )
        ).rowcount
    if meetings or insights:
        logger.warning(
            "recovered interrupted work",
            extra={"meetings_failed": meetings, "insights_failed": insights},
        )
