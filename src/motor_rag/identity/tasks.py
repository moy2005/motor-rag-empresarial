"""Celery busca `tasks` en cada app instalada."""

from motor_rag.identity.interface.tasks import send_email

__all__ = ["send_email"]
