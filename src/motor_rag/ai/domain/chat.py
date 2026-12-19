"""Texto escrito por un modelo: qué se le pide, qué devuelve y cuánto gasta."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from motor_rag.ai.domain.embeddings import AIError


@dataclass(frozen=True, slots=True)
class ChatModel:
    provider: str
    name: str
    # Neuronas por millón de tokens, para apartar antes de llamar. Lo cobrado lo dice Cloudflare.
    input_price: float = 0.0
    output_price: float = 0.0


@dataclass(frozen=True, slots=True)
class ChatRequest:
    system: str
    user: str
    max_tokens: int  # incluye el razonamiento del modelo
    temperature: float = 0.2
    timeout: int = 30  # segundos sin recibir nada


# En español, un token tiene unos 4 caracteres; con 3 la cuenta queda por arriba.
CHARS_PER_TOKEN = 3


def worst_case(model: ChatModel, request: ChatRequest) -> float:
    """Lo más que podría gastar esa llamada, en neuronas."""
    read = (len(request.system) + len(request.user)) / CHARS_PER_TOKEN
    return (read * model.input_price + request.max_tokens * model.output_price) / 1_000_000


@dataclass(frozen=True, slots=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    neurons: float = 0.0  # lo que cobra Cloudflare


class FinishReason(StrEnum):
    STOP = "stop"
    LENGTH = "length"  # llegó a `max_tokens`: el texto está cortado
    OTHER = "other"


class Purpose(StrEnum):
    """Para qué se llamó al modelo."""

    ANSWER = "chat.answer"
    REWRITE = "chat.rewrite"


class Limit(StrEnum):
    PERSON = "person"  # respuestas escritas por persona al día
    EVERYONE = "everyone"  # neuronas al día entre todas las personas


class DailyLimitError(AIError):
    """Se llegó al límite diario propio, antes que al de Cloudflare."""

    def __init__(self, limit: Limit) -> None:
        self.limit = limit
        super().__init__(limit.value)


@dataclass(frozen=True, slots=True)
class DailyLimits:
    neurons: int
    answers_per_person: int


def day_start(now: datetime) -> datetime:
    """Cloudflare renueva la cuota a las 00:00 UTC."""
    return now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


def renews_at(now: datetime) -> datetime:
    return day_start(now) + timedelta(days=1)


def check_limits(
    limits: DailyLimits, *, purpose: Purpose, reserve: float, spent: float, answers: int
) -> None:
    """`spent`: neuronas de hoy entre todos. `answers`: respuestas de hoy de esa persona."""
    if purpose is Purpose.ANSWER and answers >= limits.answers_per_person:
        raise DailyLimitError(Limit.PERSON)
    if spent + reserve > limits.neurons:
        raise DailyLimitError(Limit.EVERYONE)
