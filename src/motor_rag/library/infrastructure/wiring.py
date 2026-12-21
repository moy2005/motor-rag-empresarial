"""Piezas concretas de la biblioteca según la configuración."""

from pathlib import Path

from django.conf import settings

from motor_rag.library.domain.files import UploadLimits
from motor_rag.library.infrastructure.pdf_pages import LocalPdfPages, PdfPageCounter, RemotePdfPages
from motor_rag.library.infrastructure.signals import SignalQueue
from motor_rag.library.infrastructure.storage import LocalFileStorage


def storage() -> LocalFileStorage:
    return LocalFileStorage(Path(settings.LIBRARY_STORAGE_DIR))


def upload_limits() -> UploadLimits:
    return UploadLimits(
        max_bytes=settings.LIBRARY_MAX_UPLOAD_BYTES,
        daily_bytes=settings.LIBRARY_DAILY_UPLOAD_BYTES,
        daily_files=settings.LIBRARY_DAILY_UPLOAD_FILES,
    )


def pdf_pages() -> PdfPageCounter:
    """Con extractor aislado, la web no abre PDF (ADR 0017)."""
    url = str(settings.EXTRACTOR_URL)
    return RemotePdfPages(url) if url else LocalPdfPages()


def ingestion_queue() -> SignalQueue:
    return SignalQueue()
