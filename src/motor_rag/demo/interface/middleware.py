"""Una visita de la demo solo lee y pregunta, con un tope. Lo demás no llega a su vista."""

from collections.abc import Callable
from typing import Any
from uuid import UUID

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone

from motor_rag.identity.api import VisitInfo, spend_visit_question, visit_of

# Lo que gasta una pregunta de la visita: también pedir la respuesta redactada, que usa más IA.
_ASK = frozenset({"chat:new", "chat:conversation", "chat:write"})
# Lo único que una visita puede enviar. Una pantalla nueva queda fuera hasta agregarla aquí.
_CAN_SEND = _ASK | {"chat:vote", "retrieval:vote", "identity:logout", "demo:enter"}
# De la cuenta, solo entrar y salir: es temporal y no tiene contraseña.
_ACCOUNT = frozenset({"identity:login", "identity:logout"})


def visit_in(request: HttpRequest) -> VisitInfo | None:
    """La visita de esta petición, si la hay."""
    visit = getattr(request, "demo_visit", None)
    return visit if isinstance(visit, VisitInfo) else None


class DemoMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        return self.get_response(request)

    def process_view(
        self, request: HttpRequest, _view: Any, _args: Any, _kwargs: Any
    ) -> HttpResponse | None:
        match = request.resolver_match
        # Lo que no es de un módulo (salud, inicio) no consulta la sesión.
        if match is None or not match.namespace or not request.user.is_authenticated:
            return None
        user_id = request.user.pk
        visit = visit_of(user_id) if isinstance(user_id, UUID) else None
        if visit is None:
            return None
        if not settings.DEMO_ENABLED or visit.ends_at <= timezone.now():
            logout(request)
            return _go(request, "identity:login", "Tu visita a la demo terminó.")
        request.demo_visit = visit  # type: ignore[attr-defined]
        name = match.view_name
        sending = request.method not in {"GET", "HEAD", "OPTIONS"}
        if (sending and name not in _CAN_SEND) or (
            match.namespace == "identity" and name not in _ACCOUNT
        ):
            return _go(request, "chat:new", "En la demo solo se puede leer y preguntar.")
        asks = (sending and name in _ASK) or (name == "retrieval:search" and request.GET.get("q"))
        if asks and not spend_visit_question(user_id, settings.DEMO_QUESTIONS):
            return _go(
                request,
                "chat:new",
                "Ya usaste todas las preguntas de esta visita. Tus respuestas siguen aquí.",
            )
        return None


def _go(request: HttpRequest, name: str, text: str) -> HttpResponse:
    messages.warning(request, text)
    if request.headers.get("HX-Request"):
        response = HttpResponse(status=204)
        response["HX-Redirect"] = reverse(name)
        return response
    return redirect(name)
