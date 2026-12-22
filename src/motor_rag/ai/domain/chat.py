"""Texto escrito por un modelo: qué se le pide, qué devuelve y cuánto gasta."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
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
    timeout: int = 15  # segundos sin recibir nada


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
    """Para qué se llamó a un modelo de Cloudflare (ADR 0027)."""

    ANSWER = "chat.answer"  # respuesta escrita
    REWRITE = "chat.rewrite"  # entender una pregunta de seguimiento
    SEARCH = "search.query"  # vector de lo que se busca, también desde el chat
    SENTENCES = "chat.sentences"  # vectores de las frases que pueden responder
    INGESTION = "ingestion.chunks"  # vectores de los fragmentos de un documento
    EVALUATION = "evaluation"  # vectores de las preguntas de referencia


# Lo que corre sin una persona detrás: el worker y los comandos de evaluación.
WITHOUT_PERSON = frozenset({Purpose.INGESTION, Purpose.EVALUATION})

# Neuronas gratuitas al día en Cloudflare Workers AI.
FREE_NEURONS = 10_000


@dataclass(frozen=True, slots=True)
class Spend:
    """Lo gastado en un día de la cuota con un modelo y para un uso."""

    day: date  # día UTC: va de 00:00 a 00:00 UTC, como la cuota de Cloudflare
    model: str
    purpose: Purpose
    calls: int
    neurons: float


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
