from typing import Any

from django.conf import settings
from django.http import HttpRequest

from motor_rag.demo.domain.roles import ROLES, role_by_key
from motor_rag.demo.interface.middleware import visit_in


def demo(request: HttpRequest) -> dict[str, Any]:
    """`demo_roles`, para entrar y comparar; `demo_role`, con el que entró esta visita."""
    if not settings.DEMO_ENABLED:
        return {}
    visit = visit_in(request)
    return {"demo_roles": ROLES, "demo_role": role_by_key(visit.role) if visit else None}
