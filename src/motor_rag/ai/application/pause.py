"""Dejar de llamar un rato a la IA cuando no responde (ADR 0037).

Sin esto, con Cloudflare congelado cada pregunta esperaría de nuevo el límite completo.
"""

import threading
import time
from collections.abc import Callable

from motor_rag.ai.domain.embeddings import AIUnavailableError

FAILURES = 2  # seguidas: una sola puede ser un tropiezo
SECONDS = 30.0


class Pause:
    """Una por proceso. Al terminar la pausa se vuelve a probar: si falla, empieza otra."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._failures = 0
        self._until = 0.0

    def check(self) -> None:
        with self._lock:
            if self._clock() < self._until:
                raise AIUnavailableError("en pausa: la IA no respondió hace un momento")

    def failed(self) -> None:
        with self._lock:
            self._failures += 1
            if self._failures >= FAILURES:
                self._until = self._clock() + SECONDS

    def worked(self) -> None:
        with self._lock:
            self._failures = 0
            self._until = 0.0
