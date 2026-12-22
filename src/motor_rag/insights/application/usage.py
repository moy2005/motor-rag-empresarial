"""Panel de uso y consumo: solo para quien administra la plataforma (ADR 0027)."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID

from motor_rag.ai.api import FREE_NEURONS, daily_limits, daily_spending, day_start, renews_at
from motor_rag.chat.api import questions_by_day
from motor_rag.identity.api import PlatformRole, platform_role_of
from motor_rag.insights.domain.usage import (
    DEFAULT_PERIOD,
    PERIODS,
    DayCount,
    UsageReport,
    build_report,
)
from motor_rag.shared.domain.errors import NotFoundError


@dataclass(frozen=True, slots=True)
class Today:
    spent: float  # neuronas de hoy, vectores incluidos
    limit: int  # límite propio para todos (`AI_CHAT_DAILY_NEURONS`)
    free: int  # lo gratuito de Cloudflare
    renews_at: datetime


@dataclass(frozen=True, slots=True)
class Usage:
    today: Today
    report: UsageReport
    period: int
    first: date
    last: date


def can_view(user_id: UUID) -> bool:
    return platform_role_of(user_id) is PlatformRole.ADMIN


def period_from(value: str) -> int:
    return next((period for period in PERIODS if str(period) == value), DEFAULT_PERIOD)


def usage(user_id: UUID, period: int, now: datetime) -> Usage:
    if not can_view(user_id):
        raise NotFoundError
    start = day_start(now)
    last = start.date()
    first = last - timedelta(days=period - 1)
    since = start - timedelta(days=period - 1)
    spends = daily_spending(since)
    counts = [DayCount(d.day, d.questions, d.people) for d in questions_by_day(user_id, since)]
    report = build_report(spends, counts, first, last)
    today = Today(
        spent=report.days[0].total,
        limit=daily_limits().neurons,
        free=FREE_NEURONS,
        renews_at=renews_at(now),
    )
    return Usage(today, report, period, first, last)
