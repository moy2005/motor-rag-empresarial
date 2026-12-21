"""IA simulada para pruebas y para trabajar sin cuota: determinista y sin red.

Cada palabra suma en una dimensión elegida por su hash; textos con palabras en común quedan
cerca. No entiende sinónimos: sirve para probar el flujo, no la calidad de la búsqueda.
"""

import hashlib
import math
import re
from collections.abc import Callable, Iterator

from motor_rag.ai.domain.chat import ChatModel, ChatRequest, FinishReason, Usage
from motor_rag.ai.domain.embeddings import DIMENSIONS, EmbeddingModel

FAKE = EmbeddingModel("fake", "palabras-1024")
# Otro modelo simulado, con otros vectores: para probar el cambio de modelo (ADR 0032).
FAKE_ALT = EmbeddingModel("fake", "palabras-1024-b")
_WORD = re.compile(r"\w+", re.UNICODE)


class FakeEmbeddings:
    batch_size = 32

    def __init__(self, model: EmbeddingModel = FAKE) -> None:
        self.model = model
        self.calls: list[list[str]] = []

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        salt = "" if self.model == FAKE else f"{self.model.name}:"
        return [vector_for(salt + text) for text in texts]

    def embed_metered(self, texts: list[str]) -> tuple[list[list[float]], Usage]:
        """Cuenta las palabras como tokens y no gasta neuronas: no toca la cuota de las pruebas."""
        tokens = sum(len(_WORD.findall(text)) for text in texts)
        return self.embed(texts), Usage(input_tokens=tokens)


def vector_for(text: str) -> list[float]:
    vector = [0.0] * DIMENSIONS
    for word in _WORD.findall(text.casefold()):
        digest = hashlib.blake2b(word.encode(), digest_size=4).digest()
        vector[int.from_bytes(digest) % DIMENSIONS] += 1.0
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    # Un texto sin palabras igual recibe un vector válido (no todo ceros).
    return [v / norm for v in vector] if any(vector) else [1.0] + [0.0] * (DIMENSIONS - 1)


FAKE_CHAT = ChatModel("fake", "copia-la-primera-frase", 18_182, 27_273)
_PASSAGE = re.compile(r"<pasaje n=\"1\"[^>]*>\s*(.+)")


def copy_first_passage(request: ChatRequest) -> str:
    """Responde con el primer renglón del primer pasaje y su cita; sin pasajes, con el último
    renglón de lo que se le pidió."""
    found = _PASSAGE.search(request.user)
    if found:
        return f"{found[1].strip()} [1]"
    return request.user.strip().splitlines()[-1]


class FakeStream:
    def __init__(self, text: str) -> None:
        self._pieces: Iterator[str] = iter(re.findall(r"\S+\s*", text))
        self._written = 0
        self.finish_reason: FinishReason | None = None
        self.closed = False

    @property
    def usage(self) -> Usage:
        return Usage(100, self._written, 2.0 + self._written * 0.03)

    def __iter__(self) -> "FakeStream":
        return self

    def __next__(self) -> str:
        try:
            piece = next(self._pieces)
        except StopIteration:
            self.finish_reason = self.finish_reason or FinishReason.STOP
            raise
        self._written += 1
        return piece

    def close(self) -> None:
        self.closed = True


class FakeChat:
    model = FAKE_CHAT

    def __init__(self, reply: Callable[[ChatRequest], str] = copy_first_passage) -> None:
        self._reply = reply
        self.requests: list[ChatRequest] = []

    def stream(self, request: ChatRequest) -> FakeStream:
        self.requests.append(request)
        return FakeStream(self._reply(request))
