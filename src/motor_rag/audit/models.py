"""Punto de carga de modelos para Django. Los modelos viven en `infrastructure`."""

from motor_rag.audit.infrastructure.models import AuditEvent

__all__ = ["AuditEvent"]
