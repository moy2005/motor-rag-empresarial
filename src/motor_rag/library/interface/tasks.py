"""Tareas de Celery de la biblioteca. Solo traducen: la lógica está en `application/files.py`."""

from celery import shared_task

from motor_rag.library.application.files import delete_files
from motor_rag.library.infrastructure.repository import DjangoLibrary
from motor_rag.library.infrastructure.wiring import storage
from motor_rag.shared.infrastructure.worker_role import as_worker


@shared_task(name="library.delete_files")
def delete_pending_files() -> int:
    """Archivos de documentos eliminados que el almacén no pudo borrar en su momento."""
    library = DjangoLibrary()
    with as_worker():
        keys = library.pending()
    return delete_files(keys, deletions=library, storage=storage(), transaction=as_worker)
