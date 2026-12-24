"""Entrar a la demo con un botón, sin contraseña."""

from django.conf import settings
from django.contrib import messages
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from motor_rag.demo.application import visits
from motor_rag.demo.domain.roles import VISIT_LIFETIME, role_by_key
from motor_rag.demo.interface.middleware import visit_in
from motor_rag.identity.api import start_session
from motor_rag.shared.domain.errors import DomainError
from motor_rag.shared.interface.request_meta import client_ip, user_agent


@never_cache
@require_POST
def enter(request: HttpRequest) -> HttpResponse:
    role = role_by_key(request.POST.get("rol", ""))
    if not settings.DEMO_ENABLED or role is None:
        raise Http404
    if request.user.is_authenticated and visit_in(request) is None:
        return redirect("chat:new")  # quien tiene cuenta no la pierde por tocar el botón
    now, ip = timezone.now(), client_ip(request)
    visits.delete_ended(now)
    try:
        user_id = visits.enter(role, ip=ip, now=now, daily_visits=settings.DEMO_DAILY_VISITS)
    except DomainError as error:
        messages.error(request, error.detail)
        return redirect("identity:login")
    start_session(request, user_id, ip=ip, user_agent=user_agent(request))
    request.session.set_expiry(int(VISIT_LIFETIME.total_seconds()))
    return redirect("chat:new")
