"""Invita a una persona desde la terminal. Sirve para dar de alta a la primera administradora."""

from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.utils import timezone

from motor_rag.identity.application.invitations import invite
from motor_rag.identity.domain.errors import AccountExistsError
from motor_rag.identity.domain.roles import PlatformRole
from motor_rag.identity.interface import deps
from motor_rag.shared.infrastructure.brevo import MailRejectedError


class Command(BaseCommand):
    help = "Envía una invitación por correo para crear una cuenta."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("correo")
        parser.add_argument("nombre", help="Nombre completo, entre comillas.")
        parser.add_argument(
            "--rol",
            choices=[role.value for role in PlatformRole],
            default=PlatformRole.MEMBER.value,
            help="Rol en la plataforma. Los roles por departamento se asignan aparte.",
        )

    def handle(self, *_args: Any, **options: Any) -> None:
        base = str(settings.SITE_URL).rstrip("/")
        try:
            invite(
                options["correo"],
                options["nombre"],
                PlatformRole(options["rol"]),
                invited_by=None,
                ip="",
                now=timezone.now(),
                accounts=deps.accounts,
                invitations=deps.invitations,
                mailer=deps.direct_mailer,
                url_for=lambda path: f"{base}{path}",
            )
        except AccountExistsError as error:
            raise CommandError(error.detail) from error
        except (OSError, MailRejectedError) as error:
            raise CommandError(
                f"El correo no salió ({type(error).__name__}). Corre `probar_correo` para saber "
                "por qué y vuelve a invitar: la invitación anterior se reemplaza."
            ) from error
        self.stdout.write(self.style.SUCCESS("Invitación enviada. El enlace vale 7 días."))
