"""Pantalla de personas para el administrador de la plataforma."""

from urllib.parse import urlencode
from uuid import UUID

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from motor_rag.identity.application import administration as admin
from motor_rag.identity.domain.roles import PlatformRole
from motor_rag.identity.interface import deps
from motor_rag.identity.interface.forms import ROLE_CHOICES, InviteForm, PlatformRoleForm
from motor_rag.shared.domain.errors import DomainError, NotFoundError
from motor_rag.shared.infrastructure import queue
from motor_rag.shared.interface.request_meta import client_ip


def _actor(request: HttpRequest) -> UUID:
    actor_id = request.user.pk
    if not isinstance(actor_id, UUID):
        raise Http404
    try:
        admin.require_admin(actor_id, deps.accounts)
    except NotFoundError as missing:
        raise Http404 from missing
    return actor_id


def _place(request: HttpRequest) -> str:
    """En qué búsqueda y página de la lista estaba, para volver ahí."""
    kept = {key: request.GET[key][:100] for key in ("q", "pagina") if request.GET.get(key)}
    return f"?{urlencode(kept)}" if kept else ""


def _back(request: HttpRequest) -> HttpResponseRedirect:
    return HttpResponseRedirect(reverse("identity:people") + _place(request))


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def people(request: HttpRequest) -> HttpResponse:
    actor_id = _actor(request)
    form = InviteForm(request.POST or None, initial={"platform_role": PlatformRole.MEMBER.value})
    status = 200
    if request.method == "POST":
        if form.is_valid():
            data = form.cleaned_data
            try:
                queue.require()
                admin.invite_person(
                    actor_id,
                    data["email"],
                    data["full_name"],
                    PlatformRole(data["platform_role"]),
                    ip=client_ip(request),
                    now=timezone.now(),
                    accounts=deps.accounts,
                    invitations=deps.invitations,
                    mailer=deps.mailer,
                    url_for=deps.url_builder(request),
                )
            except DomainError as error:
                form.add_error("email", error.detail)
            else:
                messages.success(request, f"La invitación va en camino a {data['email']}.")
                return _back(request)
        status = 422
    # PostgreSQL no acepta el carácter nulo.
    text = request.GET.get("q", "").replace("\x00", "").strip()[:100]
    raw_page = request.GET.get("pagina", "")
    number = int(raw_page) if raw_page.isascii() and raw_page.isdigit() and len(raw_page) < 7 else 1
    context = {
        "form": form,
        "page": admin.list_people(actor_id, text, number, accounts=deps.accounts),
        "text": text,
        "place": _place(request),
        "invitations": admin.list_invitations(
            actor_id, now=timezone.now(), accounts=deps.accounts, invitations=deps.invitations
        ),
        "role_choices": ROLE_CHOICES,
        "me": actor_id,
    }
    return render(request, "identity/admin/people.html", context, status=status)


def _run(request: HttpRequest, action: str, user_id: UUID) -> HttpResponseRedirect:
    actor_id = _actor(request)
    ip = client_ip(request)
    try:
        if action == "desactivar":
            admin.deactivate(
                actor_id, user_id, ip=ip, accounts=deps.accounts, sessions=deps.sessions
            )
            messages.success(request, "Desactivamos la cuenta y cerramos sus sesiones.")
        elif action == "reactivar":
            admin.reactivate(actor_id, user_id, ip=ip, accounts=deps.accounts)
            messages.success(request, "Reactivamos la cuenta.")
        else:
            form = PlatformRoleForm(request.POST)
            if not form.is_valid():
                messages.error(request, "Elige un rol válido.")
                return _back(request)
            role = PlatformRole(form.cleaned_data["platform_role"])
            admin.change_platform_role(actor_id, user_id, role, ip=ip, accounts=deps.accounts)
            messages.success(request, "Guardamos el rol de plataforma.")
    except NotFoundError as missing:
        raise Http404 from missing
    except DomainError as error:
        messages.error(request, error.detail)
    return _back(request)


@login_required
@never_cache
@require_POST
def deactivate(request: HttpRequest, user_id: UUID) -> HttpResponse:
    return _run(request, "desactivar", user_id)


@login_required
@never_cache
@require_POST
def reactivate(request: HttpRequest, user_id: UUID) -> HttpResponse:
    return _run(request, "reactivar", user_id)


@login_required
@never_cache
@require_POST
def change_role(request: HttpRequest, user_id: UUID) -> HttpResponse:
    return _run(request, "rol", user_id)


@login_required
@never_cache
@require_POST
def revoke_invitation(request: HttpRequest, invitation_id: UUID) -> HttpResponse:
    actor_id = _actor(request)
    try:
        admin.revoke_invitation(
            actor_id,
            invitation_id,
            ip=client_ip(request),
            now=timezone.now(),
            accounts=deps.accounts,
            invitations=deps.invitations,
        )
    except NotFoundError as missing:
        raise Http404 from missing
    messages.success(request, "Cancelamos la invitación; su enlace ya no sirve.")
    return _back(request)
