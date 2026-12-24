"""Guardar y borrar archivos del almacén sin que la base y él se contradigan (ADR 0040)."""

from collections.abc import Callable, Iterable
from contextlib import AbstractContextManager
from typing import Protocol

from motor_rag.library.application.ports import FileStorage, IncomingFile, KeyBuilder, Library
from motor_rag.library.domain.files import FileFacts, FileStoreDownError


class PendingDeletions(Protocol):
    def claim(self, key: str) -> bool:
        """Quita el pendiente. False si ya no estaba: otro lo borró o alguien volvió a subir ese
        contenido. Hasta que termine la transacción, nadie más puede tomarlo."""


def store_file(
    facts: FileFacts,
    incoming: IncomingFile,
    *,
    storage: FileStorage,
    library: Library,
    key_for: KeyBuilder,
) -> None:
    """Guarda el contenido si el almacén no lo tiene ya."""
    key = library.blob_key(facts.sha256)
    if key is not None and storage.exists(key):
        return
    key = key_for(facts.sha256)
    # Antes de guardar: si se estaba borrando ese mismo contenido, espera a que termine.
    library.claim(key)
    with incoming.path.open("rb") as source:
        storage.save(key, source)
    library.add_blob(facts, key)


def delete_files(
    keys: Iterable[str],
    *,
    deletions: PendingDeletions,
    storage: FileStorage,
    transaction: Callable[[], AbstractContextManager[None]],
) -> int:
    """Borra los archivos pendientes. Si el almacén no responde, siguen pendientes y la tarea
    periódica lo vuelve a intentar."""
    deleted = 0
    for key in keys:
        try:
            with transaction():
                if deletions.claim(key):
                    storage.delete(key)
                    deleted += 1
        except FileStoreDownError:
            break
    return deleted
