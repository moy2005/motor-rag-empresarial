"""Departamentos y miembros. El administrador ve todos; el responsable, los suyos."""

from uuid import UUID

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from motor_rag.access.api import scope_for
from motor_rag.access.application import organization as cases
from motor_rag.access.domain.organization import DepartmentRules
from motor_rag.access.domain.policy import AccessScope, DocumentAccessPolicy
from motor_rag.access.domain.roles import DepartmentRole
from motor_rag.access.infrastructure.organization import DjangoOrganization
from motor_rag.access.interface.forms import (
    NO_LIMIT,
    RETENTION_LABELS,
    ROLE_CHOICES,
    AddMemberForm,
    DepartmentForm,
    RoleForm,
    RulesForm,
)
from motor_rag.shared.domain.errors import DomainError, NotFoundError
from motor_rag.shared.interface.request_meta import client_ip

organization = DjangoOrganization()


def _scope(request: HttpRequest) -> AccessScope:
    user_id = request.user.pk
    if not isinstance(user_id, UUID):
        raise Http404
    return scope_for(user_id)


def _to_department(department_id: UUID) -> HttpResponseRedirect:
    return redirect("access:department", department_id=department_id)


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def departments(request: HttpRequest) -> HttpResponse:
    actor = _scope(request)
    is_admin = DocumentAccessPolicy.can_manage_departments(actor)
    rows = cases.visible_departments(actor, organization=organization)
    if not is_admin and not rows:
        raise Http404
    form = DepartmentForm(request.POST or None)
    status = 200
    if request.method == "POST":
        if not is_admin:
            raise Http404
        if form.is_valid():
            try:
                created = cases.create_department(
                    actor,
                    form.cleaned_data["name"],
                    ip=client_ip(request),
                    organization=organization,
                )
            except DomainError as error:
                form.add_error("name", error.detail)
            else:
                messages.success(request, f"Creamos {created.name}. Ahora agrega a sus miembros.")
                return _to_department(created.id)
        status = 422
    context = {"departments": rows, "form": form, "is_admin": is_admin}
    return render(request, "access/departments.html", context, status=status)


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def department(request: HttpRequest, department_id: UUID) -> HttpResponse:
    actor = _scope(request)
    try:
        info, members = cases.department_members(actor, department_id, organization=organization)
    except NotFoundError as missing:
        raise Http404 from missing
    form = AddMemberForm(request.POST or None, initial={"role": DepartmentRole.READER.value})
    status = 200
    if request.method == "POST":
        if form.is_valid():
            try:
                cases.add_member_by_email(
                    actor,
                    department_id,
                    form.cleaned_data["email"],
                    DepartmentRole(form.cleaned_data["role"]),
                    ip=client_ip(request),
                    organization=organization,
                )
            except DomainError as error:
                form.add_error("email", error.detail)
            else:
                messages.success(request, "Guardamos el miembro y su rol.")
                return _to_department(department_id)
        status = 422
    context = {
        "department": info,
        "members": members,
        "form": form,
        "role_choices": ROLE_CHOICES,
        "is_admin": DocumentAccessPolicy.can_manage_departments(actor),
        "rename_form": DepartmentForm(initial={"name": info.name}),
        "retention_choices": RETENTION_LABELS,
        "retention_selected": str(info.rules.retention_days or NO_LIMIT),
        "me": actor.user_id,
    }
    return render(request, "access/department.html", context, status=status)


def _run(
    request: HttpRequest, department_id: UUID, done: str, action: str, **extra: UUID
) -> HttpResponse:
    actor = _scope(request)
    ip = client_ip(request)
    try:
        if action == "renombrar":
            form = DepartmentForm(request.POST)
            if not form.is_valid():
                messages.error(request, "Escribe un nombre de entre 2 y 80 caracteres.")
                return _to_department(department_id)
            cases.rename_department(
                actor, department_id, form.cleaned_data["name"], ip=ip, organization=organization
            )
        elif action == "reglas":
            rules_form = RulesForm(request.POST)
            if not rules_form.is_valid():
                messages.error(request, "Elige uno de los plazos de la lista.")
                return _to_department(department_id)
            rules = DepartmentRules(rules_form.retention_days, rules_form.cleaned_data["writing"])
            cases.set_department_rules(
                actor, department_id, rules, ip=ip, organization=organization
            )
        elif action == "archivar":
            cases.archive_department(
                actor, department_id, ip=ip, now=timezone.now(), organization=organization
            )
            messages.success(request, done)
            return redirect("access:departments")
        elif action == "rol":
            role_form = RoleForm(request.POST)
            if not role_form.is_valid():
                messages.error(request, "Elige un rol válido.")
                return _to_department(department_id)
            cases.set_member_role(
                actor,
                department_id,
                extra["user_id"],
                DepartmentRole(role_form.cleaned_data["role"]),
                ip=ip,
                organization=organization,
            )
        else:
            cases.remove_member(
                actor, department_id, extra["user_id"], ip=ip, organization=organization
            )
    except NotFoundError as missing:
        raise Http404 from missing
    except DomainError as error:
        messages.error(request, error.detail)
        return _to_department(department_id)
    messages.success(request, done)
    return _to_department(department_id)


@login_required
@never_cache
@require_POST
def rename(request: HttpRequest, department_id: UUID) -> HttpResponse:
    return _run(request, department_id, "Guardamos el nombre nuevo.", "renombrar")


@login_required
@never_cache
@require_POST
def rules(request: HttpRequest, department_id: UUID) -> HttpResponse:
    return _run(request, department_id, "Guardamos las reglas del departamento.", "reglas")


@login_required
@never_cache
@require_POST
def archive(request: HttpRequest, department_id: UUID) -> HttpResponse:
    return _run(
        request,
        department_id,
        "Archivamos el departamento. Sus miembros ya no tienen acceso por pertenecer a él.",
        "archivar",
    )


@login_required
@never_cache
@require_POST
def change_role(request: HttpRequest, department_id: UUID, user_id: UUID) -> HttpResponse:
    return _run(request, department_id, "Guardamos el rol.", "rol", user_id=user_id)


@login_required
@never_cache
@require_POST
def remove(request: HttpRequest, department_id: UUID, user_id: UUID) -> HttpResponse:
    return _run(
        request, department_id, "Quitamos a la persona del departamento.", "quitar", user_id=user_id
    )
