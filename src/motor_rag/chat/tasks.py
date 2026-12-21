"""Celery busca `tasks` en cada app instalada."""

from motor_rag.chat.interface.tasks import purge

__all__ = ["purge"]
