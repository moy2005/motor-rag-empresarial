"""Memoria de búsquedas en la caché de Django (ADR 0019).

Se guarda en la memoria del proceso: nada va a disco ni a la base, y se pierde al reiniciar.
Es solo un ahorro; si falta un vector, se pide otra vez a la IA.
"""

from array import array

from django.core.cache import caches

ALIAS = "query_vectors"


class CacheVectorMemory:
    def recall(self, key: str) -> list[float] | None:
        stored = caches[ALIAS].get(key)
        if not isinstance(stored, bytes):
            return None
        return array("f", stored).tolist()

    def keep(self, key: str, vector: list[float]) -> None:
        # float32: la mitad de memoria que una lista de Python y la misma precisión que guarda
        # pgvector. Unos 4 KB por pregunta.
        caches[ALIAS].set(key, array("f", vector).tobytes())
