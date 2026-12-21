from collections.abc import Sequence, Set
from typing import BinaryIO
from uuid import UUID

from motor_rag.library import api as library


class LibraryVersions:
    """`Versions` sobre la interfaz pública de la biblioteca."""

    def file(self, version_id: UUID) -> library.VersionFile | None:
        return library.version_file(version_id)

    def exists(self, storage_key: str) -> bool:
        return library.version_file_exists(storage_key)

    def open(self, storage_key: str) -> BinaryIO:
        return library.open_version_file(storage_key)

    def failed(self, version_id: UUID, detail: str) -> None:
        library.mark_version(version_id, library.VersionStatus.FAILED, detail)

    def retryable(self, version_ids: Sequence[UUID]) -> list[UUID]:
        return library.retryable_versions(version_ids)

    def reopen(self, version_id: UUID) -> None:
        library.mark_version(version_id, library.VersionStatus.PROCESSING)

    def publish(self, version_id: UUID) -> bool:
        return library.publish_version(version_id)

    def current(self, kinds: Set[library.FileKind]) -> list[tuple[UUID, UUID]]:
        return library.published_versions(kinds)
