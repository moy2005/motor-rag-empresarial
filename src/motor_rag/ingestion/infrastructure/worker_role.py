"""Transacción con el rol del worker (ADR 0015). Vive en `shared`: el chat también la usa."""

from motor_rag.shared.infrastructure.worker_role import WORKER_ROLE, as_worker

__all__ = ["WORKER_ROLE", "as_worker"]
