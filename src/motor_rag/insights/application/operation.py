"""Panel de operación: solo para quien administra la plataforma (ADR 0029)."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from motor_rag.ai.api import day_start
from motor_rag.ingestion.api import ErrorCode, failures, open_jobs, queue_status, retry_failed
from motor_rag.insights.application.usage import can_view
from motor_rag.insights.domain.operation import OperationReport, build_operation
from motor_rag.shared.domain.errors import NotFoundError


@dataclass(frozen=True, slots=True)
class Operation:
    report: OperationReport
    period: int


def operation(user_id: UUID, period: int, now: datetime) -> Operation:
    if not can_view(user_id):
        raise NotFoundError
    since = day_start(now) - timedelta(days=period - 1)
    report = build_operation(open_jobs(user_id), failures(user_id, since), queue_status())
    return Operation(report, period)


def retry(user_id: UUID, cause: str, now: datetime, *, ip: str) -> int:
    """Pide reintentar lo que sigue fallido por esa causa. Devuelve cuántas versiones eran."""
    if not can_view(user_id):
        raise NotFoundError
    try:
        code = ErrorCode(cause)
    except ValueError:
        raise NotFoundError from None
    pending = {f.code: f.unresolved for f in failures(user_id, day_start(now))}
    versions = pending.get(code, 0)
    if not versions:
        raise NotFoundError
    retry_failed(user_id, code, versions=versions, ip=ip)
    return versions
