"""Celery busca `tasks` en cada paquete que se le indica (config/celery.py)."""

from motor_rag.insights.interface.tasks import retrain_abstention

__all__ = ["retrain_abstention"]
