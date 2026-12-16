"""IA simulada para pruebas y para trabajar sin cuota: determinista y sin red.

Cada palabra suma en una dimensión elegida por su hash; textos con palabras en común quedan
cerca. No entiende sinónimos: sirve para probar el flujo, no la calidad de la búsqueda.
"""

import hashlib
import math
import re

from motor_rag.ai.domain.embeddings import DIMENSIONS, EmbeddingModel

FAKE = EmbeddingModel("fake", "palabras-1024")
_WORD = re.compile(r"\w+", re.UNICODE)


class FakeEmbeddings:
    model = FAKE
    batch_size = 32

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [vector_for(text) for text in texts]


def vector_for(text: str) -> list[float]:
    vector = [0.0] * DIMENSIONS
    for word in _WORD.findall(text.casefold()):
        digest = hashlib.blake2b(word.encode(), digest_size=4).digest()
        vector[int.from_bytes(digest) % DIMENSIONS] += 1.0
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    # Un texto sin palabras igual recibe un vector válido (no todo ceros).
    return [v / norm for v in vector] if any(vector) else [1.0] + [0.0] * (DIMENSIONS - 1)
