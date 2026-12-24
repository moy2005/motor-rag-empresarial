"""Vistas de acceso y de cuenta. Solo traducen: validan, llaman al caso de uso y responden."""

from datetime import datetime, timedelta
from uuid import UUID

from django.conf import settings
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST

from motor_rag.identity.application import authentication, invitations, recovery
from motor_rag.identity.application import second_factor as two_factor
from motor_rag.identity.application import sessions as session_cases
from motor_rag.identity.domain.accounts import Account
from motor_rag.identity.domain.errors import (
    AccountExistsError,
    InvalidCredentialsError,
    InvalidLinkError,
    InvalidSecondFactorError,
    TooManyAttemptsError,
)
from motor_rag.identity.infrastructure.models import User
from motor_rag.identity.infrastructure.qr import qr_svg
from motor_rag.identity.infrastructure.sessions import IP_KEY, USER_AGENT_KEY
from motor_rag.identity.interface import deps
from motor_rag.identity.interface.forms import (
    ChangePasswordForm,
    CodeForm,
    EmailForm,
    LoginForm,
    NewPasswordForm,
    PasswordConfirmForm,
)
from motor_rag.shared.domain.errors import NotFoundError, QueueDownError
from motor_rag.shared.interface.request_meta import client_ip, user_agent

NOTICES = {
    "sesion-cerrada": ("ok", "Cerramos esa sesión."),
    "sesiones-cerradas": ("ok", "Cerramos tus demás sesiones."),
    "contrasena-cambiada": ("ok", "Guardamos tu contraseña nueva y cerramos tus demás sesiones."),
    "verificacion-activada": ("ok", "La verificación en dos pasos está activa."),
    "verificacion-desactivada": ("info", "Desactivaste la verificación en dos pasos."),
    "codigos-nuevos": ("ok", "Generamos códigos de respaldo nuevos; los anteriores ya no sirven."),
    "contrasena-incorrecta": ("err", "La contraseña no es correcta. No cambiamos nada."),
    "demasiados-intentos": ("err", TooManyAttemptsError.title),
    "falta-contrasena": ("err", "Escribe tu contraseña actual para confirmar."),
}
PENDING_KEY = "_pending_second_factor"
PENDING_LIFETIME = timedelta(minutes=5)
NEW_CODES_KEY = "_new_backup_codes"


def _user_id(request: HttpRequest) -> UUID:
    user_id = request.user.pk
    if not isinstance(user_id, UUID):
        raise Http404
    return user_id


def _now() -> datetime:
    return timezone.now()


def _start_session(request: HttpRequest, user_id: UUID) -> None:
    user = User.objects.get(id=user_id)
    login(request, user, backend=settings.AUTHENTICATION_BACKENDS[0])
    request.session[IP_KEY] = client_ip(request) or None
    request.session[USER_AGENT_KEY] = user_agent(request)


def _next_url(request: HttpRequest) -> str:
    target = request.POST.get("next") or request.GET.get("next") or ""
    if url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return target
    return str(settings.LOGIN_REDIRECT_URL)


# Inicio y cierre de sesión


@never_cache
@csrf_protect
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def sign_in(request: HttpRequest) -> HttpResponse:
    if request.user.is_authenticated:
        return redirect(_next_url(request))
    form = LoginForm(request.POST or None)
    error = ""
    if request.method == "POST" and form.is_valid():
        try:
            result = authentication.sign_in(
                form.cleaned_data["email"],
                form.cleaned_data["password"],
                ip=client_ip(request),
                now=_now(),
                accounts=deps.accounts,
            )
        except (InvalidCredentialsError, TooManyAttemptsError) as failure:
            error = failure.detail
        else:
            if result.needs_second_factor:
                request.session.cycle_key()
                request.session[PENDING_KEY] = {
                    "user_id": str(result.account.id),
                    "until": (_now() + PENDING_LIFETIME).isoformat(),
                    "next": _next_url(request),
                }
                return redirect("identity:second_factor")
            _start_session(request, result.account.id)
            return redirect(_next_url(request))
    elif request.method == "POST":
        error = "Escribe tu correo y tu contraseña."
    status = 429 if error == TooManyAttemptsError.title else 422 if error else 200
    context = {"form": form, "error": error, "next": request.GET.get("next", "")}
    return render(request, "identity/login.html", context, status=status)


@never_cache
@csrf_protect
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def second_factor(request: HttpRequest) -> HttpResponse:
    pending = request.session.get(PENDING_KEY)
    if not pending or datetime.fromisoformat(pending["until"]) < _now():
        request.session.pop(PENDING_KEY, None)
        return redirect("identity:login")
    form = CodeForm(request.POST or None)
    error = ""
    if request.method == "POST" and form.is_valid():
        try:
            account = authentication.verify_second_factor(
                UUID(pending["user_id"]),
                form.cleaned_data["code"],
                ip=client_ip(request),
                now=_now(),
                accounts=deps.accounts,
                factors=deps.second_factors,
            )
        except (InvalidSecondFactorError, TooManyAttemptsError) as failure:
            error = failure.detail
        else:
            request.session.pop(PENDING_KEY, None)
            _start_session(request, account.id)
            return redirect(pending["next"])
    elif request.method == "POST":
        error = "Escribe el código."
    status = 429 if error == TooManyAttemptsError.title else 422 if error else 200
    return render(request, "identity/second_factor.html", {"error": error}, status=status)


@never_cache
@require_POST
def sign_out(request: HttpRequest) -> HttpResponse:
    if request.user.is_authenticated:
        authentication.record_logout(_user_id(request), ip=client_ip(request))
    logout(request)
    return redirect("identity:login")


# Recuperar contraseña e invitaciones


@never_cache
@csrf_protect
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def forgot_password(request: HttpRequest) -> HttpResponse:
    form = EmailForm(request.POST or None)
    status = 422 if request.method == "POST" else 200
    if request.method == "POST" and form.is_valid():
        try:
            recovery.request_password_reset(
                form.cleaned_data["email"],
                ip=client_ip(request),
                now=_now(),
                accounts=deps.accounts,
                links=deps.reset_links,
                mailer=deps.mailer,
                url_for=deps.url_builder(request),
            )
        except QueueDownError as error:
            form.add_error("email", error.detail)
            status = error.status
        else:
            return render(request, "identity/forgot_sent.html")
    return render(request, "identity/forgot.html", {"form": form}, status=status)


@never_cache
@csrf_protect
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def reset_password(request: HttpRequest, uidb64: str, token: str) -> HttpResponse:
    try:
        user_id = recovery.check_reset_link(uidb64, token, links=deps.reset_links)
    except InvalidLinkError as failure:
        return _invalid_link(request, failure)
    account = deps.accounts.get_active(user_id)
    if account is None:
        return _invalid_link(request, InvalidLinkError())
    form = NewPasswordForm(request.POST or None, email=account.email, full_name=account.full_name)
    if request.method == "POST" and form.is_valid():
        recovery.reset_password(
            uidb64,
            token,
            form.cleaned_data["password1"],
            ip=client_ip(request),
            accounts=deps.accounts,
            links=deps.reset_links,
            sessions=deps.sessions,
        )
        return render(request, "identity/reset_done.html")
    status = 422 if request.method == "POST" else 200
    return render(request, "identity/reset.html", {"form": form}, status=status)


@never_cache
@csrf_protect
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def accept_invitation(request: HttpRequest, token: str) -> HttpResponse:
    try:
        invitation = invitations.find_invitation(token, now=_now(), invitations=deps.invitations)
    except InvalidLinkError as failure:
        return _invalid_link(request, failure)
    form = NewPasswordForm(
        request.POST or None, email=invitation.email, full_name=invitation.full_name
    )
    error = ""
    if request.method == "POST" and form.is_valid():
        try:
            account = invitations.accept_invitation(
                token,
                form.cleaned_data["password1"],
                ip=client_ip(request),
                now=_now(),
                accounts=deps.accounts,
                invitations=deps.invitations,
            )
        except (InvalidLinkError, AccountExistsError) as failure:
            error = failure.detail
        else:
            if request.user.is_authenticated:
                logout(request)
            _start_session(request, account.id)
            return redirect(settings.LOGIN_REDIRECT_URL)
    status = 422 if request.method == "POST" else 200
    context = {"form": form, "invitation": invitation, "error": error}
    return render(request, "identity/invitation.html", context, status=status)


def _invalid_link(request: HttpRequest, failure: InvalidLinkError) -> HttpResponse:
    return render(request, "identity/invalid_link.html", {"error": failure.detail}, status=404)


# Cuenta: sesiones, contraseña y verificación en dos pasos


def _account(request: HttpRequest) -> Account:
    account = deps.accounts.get_active(_user_id(request))
    if account is None:  # La cuenta se desactivó con la sesión abierta.
        raise Http404
    return account


@login_required
@never_cache
def security(request: HttpRequest) -> HttpResponse:
    account = _account(request)
    context = {
        "account": account,
        "sessions": session_cases.list_sessions(
            account.id,
            current_key=request.session.session_key,
            now=_now(),
            sessions=deps.sessions,
        ),
        "backup_codes_left": deps.second_factors.remaining_backup_codes(account.id),
        "new_codes": request.session.pop(NEW_CODES_KEY, None),
        "notice": _notice(request.GET.get("aviso", "")),
    }
    return render(request, "identity/security.html", context)


@login_required
@never_cache
@require_POST
def revoke_session(request: HttpRequest, public_id: UUID) -> HttpResponse:
    try:
        session_cases.revoke_session(
            _user_id(request), public_id, ip=client_ip(request), sessions=deps.sessions
        )
    except NotFoundError as missing:
        # Igual que si la sesión no existiera: no se revela que es de otra persona.
        raise Http404 from missing
    return _back_to_security("sesion-cerrada")


@login_required
@never_cache
@require_POST
def revoke_other_sessions(request: HttpRequest) -> HttpResponse:
    session_cases.revoke_other_sessions(
        _user_id(request),
        current_key=request.session.session_key,
        ip=client_ip(request),
        sessions=deps.sessions,
    )
    return _back_to_security("sesiones-cerradas")


@login_required
@never_cache
@csrf_protect
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def change_password(request: HttpRequest) -> HttpResponse:
    account = _account(request)
    form = ChangePasswordForm(
        request.POST or None, email=account.email, full_name=account.full_name
    )
    if request.method == "POST" and form.is_valid():
        try:
            recovery.change_password(
                account.id,
                account.email,
                form.cleaned_data["current"],
                form.cleaned_data["password1"],
                ip=client_ip(request),
                now=_now(),
                current_key=request.session.session_key,
                accounts=deps.accounts,
                sessions=deps.sessions,
            )
        except (InvalidCredentialsError, TooManyAttemptsError) as failure:
            form.add_error("current", failure.detail)
        else:
            update_session_auth_hash(request, User.objects.get(id=account.id))
            return _back_to_security("contrasena-cambiada")
    status = 422 if request.method == "POST" else 200
    return render(request, "identity/change_password.html", {"form": form}, status=status)


@login_required
@never_cache
@csrf_protect
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def enable_second_factor(request: HttpRequest) -> HttpResponse:
    account = _account(request)
    if account.has_second_factor:
        return _back_to_security()
    secret, uri = two_factor.start_enrollment(
        account, issuer=deps.product_name(), factors=deps.second_factors
    )
    form = CodeForm(request.POST or None)
    error = ""
    if request.method == "POST" and form.is_valid():
        try:
            codes = two_factor.confirm_enrollment(
                account,
                form.cleaned_data["code"],
                ip=client_ip(request),
                now=_now(),
                factors=deps.second_factors,
            )
        except InvalidSecondFactorError as failure:
            error = failure.detail
        else:
            request.session[NEW_CODES_KEY] = codes
            return _back_to_security("verificacion-activada")
    context = {
        "secret": " ".join(secret[i : i + 4] for i in range(0, len(secret), 4)),
        "qr": qr_svg(uri),
        "error": error,
    }
    status = 422 if error else 200
    return render(request, "identity/second_factor_enable.html", context, status=status)


@login_required
@never_cache
@csrf_protect
@sensitive_post_parameters()
@require_POST
def disable_second_factor(request: HttpRequest) -> HttpResponse:
    return _with_password(request, "desactivar")


@login_required
@never_cache
@csrf_protect
@sensitive_post_parameters()
@require_POST
def regenerate_codes(request: HttpRequest) -> HttpResponse:
    return _with_password(request, "codigos")


def _with_password(request: HttpRequest, action: str) -> HttpResponse:
    account = _account(request)
    form = PasswordConfirmForm(request.POST)
    if not form.is_valid():
        return _back_to_security("falta-contrasena")
    password, ip = form.cleaned_data["password"], client_ip(request)
    try:
        if action == "desactivar":
            two_factor.disable(
                account,
                password,
                ip=ip,
                now=_now(),
                accounts=deps.accounts,
                factors=deps.second_factors,
            )
            return _back_to_security("verificacion-desactivada")
        request.session[NEW_CODES_KEY] = two_factor.regenerate_backup_codes(
            account,
            password,
            ip=ip,
            now=_now(),
            accounts=deps.accounts,
            factors=deps.second_factors,
        )
        return _back_to_security("codigos-nuevos")
    except TooManyAttemptsError:
        return _back_to_security("demasiados-intentos")
    except (InvalidCredentialsError, InvalidSecondFactorError):
        return _back_to_security("contrasena-incorrecta")


def _notice(key: str) -> dict[str, str] | None:
    if key not in NOTICES:
        return None
    tone, text = NOTICES[key]
    return {"tone": tone, "text": text}


def _back_to_security(notice: str = "") -> HttpResponseRedirect:
    url = reverse("identity:security")
    return HttpResponseRedirect(f"{url}?aviso={notice}" if notice else url)
