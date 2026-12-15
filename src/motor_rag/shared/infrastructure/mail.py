"""Correo cuando no hay servidor configurado."""

from collections.abc import Sequence

import structlog
from django.core.mail import EmailMessage
from django.core.mail.backends.base import BaseEmailBackend

logger = structlog.get_logger(__name__)


class DiscardEmailBackend(BaseEmailBackend):
    """No envía nada. Registra solo que hubo un correo: el contenido lleva enlaces secretos."""

    def send_messages(self, email_messages: Sequence[EmailMessage]) -> int:
        for message in email_messages:
            logger.warning("email_discarded", subject=message.subject, recipients=len(message.to))
        return 0
