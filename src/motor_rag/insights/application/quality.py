"""Panel de calidad: solo para quien administra la plataforma, solo cifras (ADR 0028)."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID

from motor_rag.ai.api import day_start
from motor_rag.chat.api import answers_by_day, votes_by_day
from motor_rag.insights.application.usage import can_view
from motor_rag.insights.domain.quality import QualityReport, build_quality
from motor_rag.retrieval.api import search_votes_by_day
from motor_rag.shared.domain.errors import NotFoundError


@dataclass(frozen=True, slots=True)
class Quality:
    report: QualityReport
    period: int
    first: date
    last: date


def quality(user_id: UUID, period: int, now: datetime) -> Quality:
    if not can_view(user_id):
        raise NotFoundError
    start = day_start(now)
    since = start - timedelta(days=period - 1)
    report = build_quality(
        answers_by_day(user_id, since),
        votes_by_day(user_id, since),
        search_votes_by_day(user_id, since),
        start.date(),
    )
    return Quality(report, period, since.date(), start.date())
