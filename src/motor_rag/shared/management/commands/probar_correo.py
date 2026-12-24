"""Comprueba la cuenta de Brevo de `.env`. Sin dirección no manda nada; con una, le manda un
correo de prueba.

Uso: python manage.py probar_correo [tu-correo]
"""

from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser

from motor_rag.shared.infrastructure.brevo import (
    BrevoClient,
    MailDownError,
    MailRejectedError,
    account,
)

HINTS = {
    401: "Revisa BREVO_API_KEY (empieza con «xkeysib-») y que en Brevo, Security > Authorized "
    "IPs, no esté activo «Block unknown IP addresses».",
    402: "La cuenta no está activada o ya no tiene envíos por hoy.",
    403: "La cuenta no tiene permiso para mandar correos: revisa si Brevo pide activarla.",
}


class Command(BaseCommand):
    help = "Comprueba que Brevo acepta la clave y, con una dirección, manda un correo de prueba."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("correo", nargs="?", default="")

    def handle(self, *_args: Any, **options: Any) -> None:
        sender = account()
        if not (sender.key and sender.from_email):
            raise CommandError("Faltan BREVO_API_KEY o BREVO_FROM_EMAIL en .env.")
        client = BrevoClient(sender, api=settings.BREVO_API_URL)
        subject = f"Correo de prueba de {sender.from_name}"
        text = f"Si lees esto, {settings.PRODUCT_DISPLAY_NAME} ya puede mandar correos.\n"
        try:
            client.send(sender.from_email, subject, text, dry_run=True)
            self.stdout.write("ok  Brevo acepta la clave y el formato (sin mandar nada)")
            if options["correo"]:
                client.send(options["correo"], subject, text)
                self.stdout.write("ok  Brevo aceptó el correo de prueba")
        except MailRejectedError as error:
            hint = HINTS.get(error.status, "Revisa que BREVO_FROM_EMAIL esté verificado en Brevo.")
            raise CommandError(f"{error}. {hint}") from error
        except MailDownError as error:
            raise CommandError(f"{error}. Inténtalo en unos minutos.") from error
        done = (
            "Revisa que haya llegado, también en spam."
            if options["correo"]
            else "Para mandar uno de verdad: python manage.py probar_correo tu-correo"
        )
        self.stdout.write(self.style.SUCCESS(done))
