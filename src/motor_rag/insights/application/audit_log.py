"""Consulta y exportación de la bitácora. Solo para administración y auditoría."""

from collections.abc import Iterator
from dataclasses import dataclass
from uuid import UUID

from motor_rag.access.api import department_names
from motor_rag.audit.api import AuditFilter, AuditRecord, export_events, list_events, record_event
from motor_rag.identity.api import PlatformRole, names_by_id, platform_role_of
from motor_rag.insights.domain.audit_labels import (
    detail_key,
    detail_value,
    label_for,
    object_type_label,
    safe_cell,
)
from motor_rag.shared.domain.errors import NotFoundError

PAGE_SIZE = 50
EXPORT_LIMIT = 10_000
VIEWERS = frozenset({PlatformRole.ADMIN, PlatformRole.AUDITOR})
EXPORT_HEADER = [
    "fecha",
    "accion",
    "descripcion",
    "quien",
    "sobre_que",
    "id_objeto",
    "detalle",
    "ip",
]


@dataclass(frozen=True, slots=True)
class LogRow:
    record: AuditRecord
    label: str
    actor: str
    subject: str
    details: list[tuple[str, str]]


@dataclass(frozen=True, slots=True)
class LogPage:
    rows: list[LogRow]
    next_before: int | None


def can_view(user_id: UUID) -> bool:
    return platform_role_of(user_id) in VIEWERS


def _require_viewer(user_id: UUID) -> None:
    if not can_view(user_id):
        raise NotFoundError


def _uuid(value: object) -> UUID | None:
    try:
        return UUID(str(value))
    except ValueError:
        return None


class _Names:
    """Resuelve en dos consultas los nombres de personas y departamentos de una página."""

    def __init__(self, records: list[AuditRecord]) -> None:
        people: set[UUID] = set()
        departments: set[UUID] = set()
        for record in records:
            if record.actor_id:
                people.add(record.actor_id)
            target = _uuid(record.object_id) if record.object_id else None
            if target and record.object_type == "user":
                people.add(target)
            elif target and record.object_type == "department":
                departments.add(target)
            person = _uuid(record.metadata.get("user_id", ""))
            if person:
                people.add(person)
            for key in ("department_id", "to_department_id"):
                department = _uuid(record.metadata.get(key, ""))
                if department:
                    departments.add(department)
        self.people = names_by_id(people)
        self.departments = department_names(departments)

    def person(self, value: object) -> str:
        user_id = _uuid(value)
        return self.people.get(user_id, str(value)) if user_id else str(value)

    def actor(self, record: AuditRecord) -> str:
        if record.actor_id is None:
            return "Sistema o persona sin sesión"
        return self.person(record.actor_id)

    def subject(self, record: AuditRecord) -> str:
        if not record.object_type:
            return ""
        kind = object_type_label(record.object_type)
        target = _uuid(record.object_id)
        if target and record.object_type == "user":
            return f"{kind}: {self.person(target)}"
        if target and record.object_type == "department":
            return f"{kind}: {self.departments.get(target, record.object_id)}"
        return kind

    def department(self, value: object) -> str:
        department_id = _uuid(value)
        return self.departments.get(department_id, str(value)) if department_id else str(value)

    def details(self, record: AuditRecord) -> list[tuple[str, str]]:
        resolvers = {
            "user_id": self.person,
            "department_id": self.department,
            "to_department_id": self.department,
        }
        return [
            (detail_key(key), resolvers.get(key, detail_value)(value))
            for key, value in sorted(record.metadata.items())
        ]


def _rows(records: list[AuditRecord]) -> list[LogRow]:
    names = _Names(records)
    return [
        LogRow(r, label_for(r.action), names.actor(r), names.subject(r), names.details(r))
        for r in records
    ]


def page(user_id: UUID, criteria: AuditFilter, *, before_id: int | None) -> LogPage:
    _require_viewer(user_id)
    records = list_events(criteria, before_id=before_id, limit=PAGE_SIZE + 1)
    has_more = len(records) > PAGE_SIZE
    records = records[:PAGE_SIZE]
    return LogPage(_rows(records), records[-1].id if has_more and records else None)


def _detail(row: LogRow) -> str:
    return "; ".join(f"{key}: {value}" for key, value in row.details)


def export(user_id: UUID, criteria: AuditFilter, *, ip: str) -> Iterator[list[str]]:
    """Registra la exportación antes de entregarla y devuelve filas listas para CSV."""
    _require_viewer(user_id)
    record_event(
        "audit.log_exported",
        actor_id=user_id,
        metadata={
            "action_prefix": criteria.action_prefix,
            "person_filter": criteria.person_id is not None,
            "since": criteria.since.isoformat() if criteria.since else "",
            "until": criteria.until.isoformat() if criteria.until else "",
        },
        ip=ip or None,
    )
    return _export_rows(criteria)


def _export_rows(criteria: AuditFilter) -> Iterator[list[str]]:
    yield EXPORT_HEADER
    batch: list[AuditRecord] = []
    for record in export_events(criteria, limit=EXPORT_LIMIT):
        batch.append(record)
        if len(batch) == 500:
            yield from _export_batch(batch)
            batch = []
    yield from _export_batch(batch)


def _export_batch(records: list[AuditRecord]) -> Iterator[list[str]]:
    for row in _rows(records):
        r = row.record
        yield [
            safe_cell(value)
            for value in (
                r.created_at.isoformat(),
                r.action,
                row.label,
                row.actor,
                row.subject,
                r.object_id,
                _detail(row),
                r.ip,
            )
        ]
