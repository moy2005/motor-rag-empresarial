"""Corta una subida en cuanto pasa del tamaño máximo, sin guardar el resto.

Django lee el formulario antes de llegar a la vista (lo hace la protección CSRF), así que el
límite tiene que aplicarse aquí, mientras llegan los datos.
"""

from typing import Any

from django.conf import settings
from django.core.files.uploadhandler import FileUploadHandler, StopUpload

from motor_rag.library.interface.forms import MAX_FILES_PER_UPLOAD

TOO_LARGE = "upload_too_large"
# Margen para los demás campos del formulario.
FORM_OVERHEAD = 64 * 1024


class SizeLimitUploadHandler(FileUploadHandler):
    def handle_raw_input(
        self,
        input_data: Any,  # noqa: ARG002 (firma de Django)
        META: dict[str, Any],  # noqa: N803, ARG002
        content_length: int,
        boundary: str,  # noqa: ARG002
        encoding: str | None = None,  # noqa: ARG002
    ) -> None:
        # El límite es por archivo; sin JavaScript pueden llegar varios en una petición. Nunca
        # más de lo que una persona puede subir en 24 horas (fase 9).
        self.limit: int = settings.LIBRARY_MAX_UPLOAD_BYTES
        files = min(self.limit * MAX_FILES_PER_UPLOAD, settings.LIBRARY_DAILY_UPLOAD_BYTES)
        total = files + FORM_OVERHEAD
        self.declared_too_large = content_length > total

    def _stop(self) -> None:
        if self.request is not None:
            setattr(self.request, TOO_LARGE, True)
        raise StopUpload(connection_reset=False)

    def new_file(self, *args: Any, **kwargs: Any) -> None:
        super().new_file(*args, **kwargs)
        if self.declared_too_large:
            self._stop()

    def receive_data_chunk(self, raw_data: bytes, start: int) -> bytes:
        if start + len(raw_data) > self.limit:
            self._stop()
        return raw_data

    def file_complete(self, file_size: int) -> None:  # noqa: ARG002
        return None
