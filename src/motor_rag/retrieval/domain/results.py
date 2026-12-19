"""Lo que devuelve una búsqueda."""

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from motor_rag.retrieval.domain.fusion import Ranked
from motor_rag.retrieval.domain.signals import Signals


class Degradation(StrEnum):
    """Por qué faltó la búsqueda por significado. La léxica y la de códigos siguen."""

    AI_QUOTA = "ai_quota"  # se agotó la cuota diaria
    AI_UNAVAILABLE = "ai_unavailable"  # la IA no respondió o no está configurada


@dataclass(frozen=True, slots=True)
class Passage:
    """Un fragmento encontrado, con lo necesario para mostrarlo y citarlo."""

    chunk_id: UUID
    document_id: UUID
    version_id: UUID
    title: str
    department_id: UUID
    heading_path: tuple[str, ...]
    content: str
    pages: tuple[int, ...]  # vacío si no se sabe, como en Word sin LibreOffice
    ranked: Ranked | None = None  # None si no viene de una búsqueda, como una cita


@dataclass(frozen=True, slots=True)
class SearchResult:
    passages: tuple[Passage, ...]
    degradation: Degradation | None = None
    signals: Signals | None = None  # None si la persona no puede leer nada
    # La neurona de abstención cree que ningún pasaje responde (ADR 0020). Se muestran igual.
    no_clear_answer: bool = False
    # «proveedor/nombre» con que se midieron las señales.
    embedding_model: str = ""
