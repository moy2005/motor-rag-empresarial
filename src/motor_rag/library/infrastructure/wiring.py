"""Piezas concretas de la biblioteca según la configuración."""

from pathlib import Path

from django.conf import settings

from motor_rag.library.domain.files import UploadLimits
from motor_rag.library.infrastructure.signals import SignalQueue
from motor_rag.library.infrastructure.storage import LocalFileStorage


def storage() -> LocalFileStorage:
    return LocalFileStorage(Path(settings.LIBRARY_STORAGE_DIR))


def upload_limits() -> UploadLimits:
    return UploadLimits(max_bytes=settings.LIBRARY_MAX_UPLOAD_BYTES)


def ingestion_queue() -> SignalQueue:
    return SignalQueue()
