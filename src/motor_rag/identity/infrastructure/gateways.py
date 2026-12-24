"""Implementación de los puertos de `application` con el ORM y el correo de Django."""

import json
from collections.abc import Mapping
from datetime import datetime
from uuid import UUID, uuid4

from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q, QuerySet
from django.db.models.functions import Lower
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from motor_rag.identity.domain.accounts import (
    Account,
    InvitationSummary,
    PersonSummary,
    SessionInfo,
)
from motor_rag.identity.domain.roles import PlatformRole
from motor_rag.identity.domain.user_agent import describe
from motor_rag.identity.infrastructure.models import (
    BackupCode,
    Invitation,
    TotpDevice,
    User,
    UserSession,
    normalize_email,
)
from motor_rag.identity.infrastructure.secret_box import EMAIL, seal, unseal
from motor_rag.shared.domain.errors import QueueDownError
from motor_rag.shared.infrastructure import queue

SEND_EMAIL_TASK = "identity.send_email"


def to_account(user: User) -> Account:
    device = TotpDevice.objects.filter(user=user, confirmed_at__isnull=False)
    return Account(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        platform_role=PlatformRole(user.platform_role),
        has_second_factor=device.exists(),
    )


def to_person(user: User, with_second_factor: set[UUID]) -> PersonSummary:
    return PersonSummary(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        platform_role=PlatformRole(user.platform_role),
        is_active=user.is_active,
        has_second_factor=user.id in with_second_factor,
        joined_at=user.date_joined,
        last_login=user.last_login,
    )


def _with_second_factor(user_ids: list[UUID]) -> set[UUID]:
    return set(
        TotpDevice.objects.filter(user_id__in=user_ids, confirmed_at__isnull=False).values_list(
            "user_id", flat=True
        )
    )


def _matching(text: str) -> QuerySet[User]:
    people = User.objects.filter(visit__isnull=True)  # sin las visitas de la demo
    if not text:
        return people
    return people.filter(Q(full_name__icontains=text) | Q(email__icontains=text))


class DjangoAccounts:
    def count_people(self, text: str) -> int:
        return _matching(text).count()

    def list_people(self, text: str, offset: int, limit: int) -> list[PersonSummary]:
        ordered = _matching(text).order_by("-is_active", Lower("full_name"), "email")
        users = list(ordered[offset : offset + limit])
        enabled = _with_second_factor([user.id for user in users])
        return [to_person(user, enabled) for user in users]

    def find_person(self, user_id: UUID) -> PersonSummary | None:
        user = User.objects.filter(id=user_id).first()
        return to_person(user, _with_second_factor([user.id])) if user else None

    def set_active(self, user_id: UUID, active: bool) -> None:
        User.objects.filter(id=user_id).update(is_active=active)

    def set_platform_role(self, user_id: UUID, role: PlatformRole) -> None:
        User.objects.filter(id=user_id).update(platform_role=role.value)

    def check_password(self, email: str, password: str) -> Account | None:
        # `authenticate` ejecuta el hash aunque el correo no exista: no revela cuáles existen.
        user = authenticate(username=email, password=password)
        return to_account(user) if isinstance(user, User) else None

    def find_active_by_email(self, email: str) -> Account | None:
        user = User.objects.filter(email=normalize_email(email), is_active=True).first()
        return to_account(user) if user else None

    def get_active(self, user_id: UUID) -> Account | None:
        user = User.objects.filter(id=user_id, is_active=True).first()
        return to_account(user) if user else None

    def exists(self, email: str) -> bool:
        return User.objects.filter(email=normalize_email(email)).exists()

    def create(
        self, email: str, full_name: str, password: str, platform_role: PlatformRole
    ) -> Account:
        user = User.objects.create_user(
            email, full_name, password, platform_role=platform_role.value
        )
        return to_account(user)

    def set_password(self, user_id: UUID, password: str) -> None:
        user = User.objects.get(id=user_id)
        user.set_password(password)
        user.save(update_fields=["password"])

    def touch_last_login(self, user_id: UUID, when: datetime) -> None:
        User.objects.filter(id=user_id).update(last_login=when)


class DjangoPasswordResetLinks:
    """Enlace sin estado de Django: deja de servir al cambiar la contraseña o al entrar."""

    def path_for(self, user_id: UUID) -> str:
        return self._path(User.objects.get(id=user_id))

    def decoy_path(self) -> str:
        """Las mismas consultas y la misma firma que una cuenta real, para tardar igual."""
        nobody = uuid4()
        TotpDevice.objects.filter(user_id=nobody, confirmed_at__isnull=False).exists()
        user = User.objects.filter(id=nobody).first()
        return self._path(user or User(id=nobody, email="nadie@docta.invalid"))

    def _path(self, user: User) -> str:
        uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)
        return reverse("identity:reset", kwargs={"uidb64": uidb64, "token": token})

    def user_for(self, uidb64: str, token: str) -> UUID | None:
        try:
            pk = urlsafe_base64_decode(uidb64).decode()
            user = User.objects.get(pk=pk, is_active=True)
        except (ValueError, TypeError, OverflowError, User.DoesNotExist):
            return None
        return user.id if default_token_generator.check_token(user, token) else None


class DjangoInvitations:
    def replace_pending(
        self,
        email: str,
        full_name: str,
        platform_role: PlatformRole,
        token_hash: str,
        invited_by: UUID | None,
        expires_at: datetime,
    ) -> UUID:
        with transaction.atomic():
            Invitation.objects.filter(
                email__iexact=email, accepted_at__isnull=True, revoked_at__isnull=True
            ).update(revoked_at=timezone.now())
            invitation = Invitation.objects.create(
                email=email,
                full_name=full_name,
                platform_role=platform_role.value,
                token_hash=token_hash,
                invited_by_id=invited_by,
                expires_at=expires_at,
            )
        return invitation.id

    def find_pending(self, token_hash: str, now: datetime) -> Invitation | None:
        return Invitation.objects.filter(
            token_hash=token_hash,
            accepted_at__isnull=True,
            revoked_at__isnull=True,
            expires_at__gt=now,
        ).first()

    def mark_accepted(self, invitation_id: UUID, when: datetime) -> None:
        Invitation.objects.filter(id=invitation_id).update(accepted_at=when)

    def list_pending(self, now: datetime) -> list[InvitationSummary]:
        rows = Invitation.objects.filter(
            accepted_at__isnull=True, revoked_at__isnull=True, expires_at__gt=now
        ).order_by("-created_at")
        return [
            InvitationSummary(
                id=row.id,
                email=row.email,
                full_name=row.full_name,
                platform_role=PlatformRole(row.platform_role),
                created_at=row.created_at,
                expires_at=row.expires_at,
            )
            for row in rows
        ]

    def revoke(self, invitation_id: UUID, when: datetime) -> bool:
        return (
            Invitation.objects.filter(
                id=invitation_id, accepted_at__isnull=True, revoked_at__isnull=True
            ).update(revoked_at=when)
            > 0
        )


class DjangoSecondFactors:
    def start(self, user_id: UUID, secret: str) -> None:
        TotpDevice.objects.update_or_create(
            user_id=user_id,
            confirmed_at__isnull=True,
            defaults={"secret": seal(secret), "last_used_step": None},
        )

    def pending_secret(self, user_id: UUID) -> str | None:
        device = TotpDevice.objects.filter(user_id=user_id, confirmed_at__isnull=True).first()
        return unseal(device.secret) if device else None

    def confirm(self, user_id: UUID, step: int, code_hashes: list[str], when: datetime) -> None:
        with transaction.atomic():
            TotpDevice.objects.filter(user_id=user_id, confirmed_at__isnull=True).update(
                confirmed_at=when, last_used_step=step
            )
            self.replace_backup_codes(user_id, code_hashes)

    def secret_and_last_step(self, user_id: UUID) -> tuple[str, int | None] | None:
        device = TotpDevice.objects.filter(user_id=user_id, confirmed_at__isnull=False).first()
        return (unseal(device.secret), device.last_used_step) if device else None

    def accept_step(self, user_id: UUID, step: int) -> bool:
        # Actualización condicional: dos peticiones con el mismo código no pasan las dos.
        updated = TotpDevice.objects.filter(
            Q(last_used_step__isnull=True) | Q(last_used_step__lt=step),
            user_id=user_id,
            confirmed_at__isnull=False,
        ).update(last_used_step=step)
        return updated == 1

    def use_backup_code(self, user_id: UUID, code_hash: str, when: datetime) -> bool:
        updated = BackupCode.objects.filter(
            user_id=user_id, code_hash=code_hash, used_at__isnull=True
        ).update(used_at=when)
        return updated == 1

    def replace_backup_codes(self, user_id: UUID, code_hashes: list[str]) -> None:
        with transaction.atomic():
            BackupCode.objects.filter(user_id=user_id).delete()
            BackupCode.objects.bulk_create(
                BackupCode(user_id=user_id, code_hash=code_hash) for code_hash in code_hashes
            )

    def remaining_backup_codes(self, user_id: UUID) -> int:
        return BackupCode.objects.filter(user_id=user_id, used_at__isnull=True).count()

    def remove(self, user_id: UUID) -> None:
        with transaction.atomic():
            TotpDevice.objects.filter(user_id=user_id).delete()
            BackupCode.objects.filter(user_id=user_id).delete()


class DjangoSessions:
    def list_active(
        self, user_id: UUID, current_key: str | None, now: datetime
    ) -> list[SessionInfo]:
        rows = UserSession.objects.filter(user_id=user_id, expire_date__gt=now).order_by(
            "-created_at"
        )
        return [
            SessionInfo(
                public_id=row.public_id,
                started_at=row.created_at,
                ip=row.ip,
                device=describe(row.user_agent),
                is_current=row.session_key == current_key,
            )
            for row in rows
        ]

    def revoke(self, user_id: UUID, public_id: UUID) -> bool:
        deleted, _ = UserSession.objects.filter(user_id=user_id, public_id=public_id).delete()
        return deleted > 0

    def revoke_all_except(self, user_id: UUID, keep_key: str | None) -> int:
        rows = UserSession.objects.filter(user_id=user_id)
        if keep_key:
            rows = rows.exclude(session_key=keep_key)
        deleted, _ = rows.delete()
        return deleted


class DjangoMailer:
    """Correos en texto plano desde `ui/templates/identity/email/`, en el momento."""

    def send(self, to: str | None, template: str, context: Mapping[str, str]) -> None:
        if to is None:
            return
        context = {**context, "product_name": settings.PRODUCT_DISPLAY_NAME}
        subject = render_to_string(f"identity/email/{template}_subject.txt", context).strip()
        body = render_to_string(f"identity/email/{template}.txt", context)
        send_mail(subject, body, None, [to])


class QueuedMailer:
    """Lo manda el worker, con reintentos (ADR 0041). Va cifrado: lleva un enlace secreto, y la
    cola o un registro no deben poder leerlo. El worker no consulta cuentas: recibe todo hecho."""

    def send(self, to: str | None, template: str, context: Mapping[str, str]) -> None:
        letter = json.dumps({"to": to, "template": template, "context": dict(context)})
        if not queue.send(SEND_EMAIL_TASK, seal(letter, EMAIL)):
            raise QueueDownError("El correo no pudo salir. Inténtalo en unos minutos.")


def send_sealed(sealed: str) -> None:
    letter = json.loads(unseal(sealed, EMAIL))
    DjangoMailer().send(letter["to"], letter["template"], letter["context"])
