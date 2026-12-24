"""Menú de la cuenta y la gestión: cada persona ve solo lo que puede usar."""

from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from django.http import HttpRequest
from django.urls import reverse

from motor_rag.access.api import DocumentAccessPolicy, scope_for
from motor_rag.identity.api import PlatformRole, platform_role_of


@dataclass(frozen=True, slots=True)
class NavItem:
    label: str
    url: str
    icon: str
    current: bool


def _items(request: HttpRequest, user_id: UUID) -> list[NavItem]:
    match = request.resolver_match
    here = (match.namespace, match.url_name or "") if match else ("", "")
    role = platform_role_of(user_id)
    scope = scope_for(user_id)
    manages = any(
        DocumentAccessPolicy.can_manage_members(scope, department)
        for department in scope.department_ids
    )
    entries: list[tuple[str, str, str, bool]] = [
        ("Preguntar", "chat:new", "chat", here[0] == "chat"),
        ("Buscar", "retrieval:search", "search", here[0] == "retrieval"),
        ("Biblioteca", "library:index", "library", here[0] == "library"),
    ]
    if getattr(request, "demo_visit", None) is None:  # la cuenta de una visita es temporal
        security = here[0] == "identity" and here[1] != "people"
        entries.append(("Seguridad", "identity:security", "lock", security))
    if role is PlatformRole.ADMIN or manages:
        entries.append(("Departamentos", "access:departments", "users", here[0] == "access"))
    if role is PlatformRole.ADMIN:
        entries.append(("Personas", "identity:people", "user", here == ("identity", "people")))
        entries.append(("Uso", "insights:usage", "chart", here == ("insights", "usage")))
        quality = here[0] == "insights" and here[1].startswith("quality")
        entries.append(("Calidad", "insights:quality", "thumb-up", quality))
        working = here[0] == "insights" and here[1].startswith("operation")
        entries.append(("Operación", "insights:operation", "loader", working))
    if role in {PlatformRole.ADMIN, PlatformRole.AUDITOR}:
        log = here in {("insights", "audit_log"), ("insights", "audit_log_csv")}
        entries.append(("Bitácora", "insights:audit_log", "clock", log))
    return [NavItem(label, reverse(name), icon, current) for label, name, icon, current in entries]


def navigation(request: HttpRequest) -> dict[str, Callable[[], list[NavItem]]]:
    """Se calcula solo si la plantilla lo usa: las páginas públicas no consultan la base."""
    user = getattr(request, "user", None)
    user_id = getattr(user, "pk", None)
    if user is None or not user.is_authenticated or not isinstance(user_id, UUID):
        return {}
    return {"account_nav": lambda: _items(request, user_id)}
