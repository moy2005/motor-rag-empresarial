"""Celery busca `tasks` en cada app instalada."""

from motor_rag.library.interface.tasks import delete_pending_files

__all__ = ["delete_pending_files"]
