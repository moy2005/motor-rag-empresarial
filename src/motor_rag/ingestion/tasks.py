"""Celery busca `tasks` en cada app instalada."""

from motor_rag.ingestion.interface.tasks import recover, run_job

__all__ = ["recover", "run_job"]
