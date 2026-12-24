"""Correo por la API de Brevo, para un alojamiento que bloquea SMTP (ADR 0041).

Sin la biblioteca oficial: es una sola llamada. Los registros nunca llevan la dirección ni el
contenido, que trae enlaces secretos.
"""

import http.client
import json
import re
import urllib.error
import urllib.request
from collections.abc import Sequence
from dataclasses import dataclass, field

import structlog
from django.conf import settings
from django.core.mail import EmailMessage
from django.core.mail.backends.base import BaseEmailBackend

logger = structlog.get_logger(__name__)

API = "https://api.brevo.com"
TIMEOUT_SECONDS = 15
# Dominios reservados: nadie los recibe y cada rebote daña la reputación de la cuenta.
RESERVED = re.compile(
    r"@(.+\.)?(test|example|invalid|localhost|local|example\.(com|net|org))$", re.IGNORECASE
)


class MailDownError(ConnectionError):
    """Brevo no responde o pide esperar: vale la pena reintentar."""


class MailRejectedError(Exception):
    """Brevo no aceptó el correo: reintentar daría lo mismo. `code` es la causa según Brevo."""

    def __init__(self, status: int, code: str) -> None:
        self.status = status
        self.code = code
        super().__init__(f"Brevo rechazó el correo: {status} {code}")


@dataclass(frozen=True, slots=True)
class Account:
    key: str = field(repr=False)
    from_email: str
    from_name: str


def account() -> Account:
    return Account(
        key=settings.BREVO_API_KEY.get_secret_value(),
        from_email=settings.BREVO_FROM_EMAIL,
        from_name=settings.BREVO_FROM_NAME or settings.PRODUCT_DISPLAY_NAME,
    )


class BrevoClient:
    def __init__(self, sender: Account, *, api: str = "", timeout: int = TIMEOUT_SECONDS) -> None:
        self._sender = sender
        self._url = f"{api or API}/v3/smtp/email"
        self._timeout = timeout

    def send(self, to: str, subject: str, text: str, *, dry_run: bool = False) -> None:
        """Con `dry_run`, Brevo revisa la clave y el formato, y no manda nada."""
        message: dict[str, object] = {
            "sender": {"email": self._sender.from_email, "name": self._sender.from_name},
            # Sin seguimiento por persona de quién abre o toca un enlace.
            "to": [{"email": to, "contactPixelTrackingConsent": False}],
            "subject": subject,
            "textContent": text,
        }
        if dry_run:
            message["headers"] = {"X-Sib-Sandbox": "drop"}
        request = urllib.request.Request(  # noqa: S310 (dirección fija)
            self._url,
            data=json.dumps(message).encode(),
            headers={
                "api-key": self._sender.key,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        try:
            urllib.request.urlopen(request, timeout=self._timeout).close()  # noqa: S310
        except urllib.error.HTTPError as error:
            with error:
                status, code = error.code, _code(error)
            if status == http.HTTPStatus.TOO_MANY_REQUESTS or status >= 500:
                raise MailDownError(f"Brevo respondió {status}") from None
            raise MailRejectedError(status, code) from None
        except (OSError, http.client.HTTPException) as error:
            raise MailDownError(f"Brevo no responde: {type(error).__name__}") from None


class BrevoEmailBackend(BaseEmailBackend):
    """Correos de texto plano. El remitente es siempre el que se verificó en Brevo."""

    def send_messages(self, email_messages: Sequence[EmailMessage]) -> int:
        client = BrevoClient(account(), api=settings.BREVO_API_URL)
        sent = 0
        for message in email_messages:
            for to in message.to:
                if RESERVED.search(to):
                    logger.warning("email_skipped", reason="reserved_domain")
                    continue
                client.send(to, str(message.subject), str(message.body))
                sent += 1
        return sent


def _code(error: urllib.error.HTTPError) -> str:
    """Solo el código: el mensaje de Brevo puede repetir la dirección."""
    try:
        code = str(json.loads(error.read(10_000))["code"])
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
        return "sin_codigo"
    return code if re.fullmatch(r"[a-z_]{1,60}", code) else "sin_codigo"
