"""Tareas de Celery de identidad. Solo traducen."""

from celery import shared_task

from motor_rag.identity.infrastructure.gateways import SEND_EMAIL_TASK, send_sealed


# OSError: la red, SMTP o Brevo sin responder. Lo que Brevo rechaza no se reintenta. Seis
# intentos más en unos diez minutos; el enlace para recuperar la contraseña vale una hora.
@shared_task(
    name=SEND_EMAIL_TASK,
    autoretry_for=(OSError,),
    retry_backoff=10,
    retry_backoff_max=300,
    max_retries=6,
)
def send_email(sealed: str) -> None:
    send_sealed(sealed)
