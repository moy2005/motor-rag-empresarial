"""Con qué roles se entra a la demo. Todos solo leen: así los permisos de siempre impiden subir,
compartir o administrar, sin reglas aparte."""

from dataclasses import dataclass
from datetime import timedelta

from motor_rag.shared.domain.errors import DomainError

VISIT_LIFETIME = timedelta(hours=24)
VISITS_PER_IP = 20
VISITS_PER_IP_WINDOW = timedelta(hours=1)
ENTERED = "demo.entered"


@dataclass(frozen=True, slots=True)
class DemoRole:
    key: str
    label: str
    person: str  # cómo aparece la cuenta
    departments: tuple[str, ...]  # identificadores que crea `cargar_corpus`
    question: str  # solo este rol encuentra la respuesta, salvo la general


ROLES = (
    DemoRole(
        "rh",
        "Lectora de Recursos Humanos",
        "Visita de Recursos Humanos",
        ("eval-rh",),
        "¿Cuántos días tiene un candidato para aceptar una oferta de empleo?",
    ),
    DemoRole(
        "finanzas",
        "Lector de Finanzas",
        "Visita de Finanzas",
        ("eval-fin",),
        "¿Cuál es el gasto máximo que se puede pagar con caja chica?",
    ),
    DemoRole(
        "operaciones",
        "Lectora de Operaciones",
        "Visita de Operaciones",
        ("eval-ops",),
        "¿Cuál es la velocidad máxima de los montacargas en el almacén?",
    ),
    DemoRole(
        "general",
        "Persona sin departamento",
        "Visita sin departamento",
        (),
        "¿Cuántos días de vacaciones me tocan al cumplir 3 años en la empresa?",
    ),
)


def role_by_key(key: str) -> DemoRole | None:
    return next((role for role in ROLES if role.key == key), None)


class DemoFullError(DomainError):
    code = "demo_full"
    title = "La demo ya recibió muchas visitas. Inténtalo más tarde."
    status = 429


class DemoNotReadyError(DomainError):
    code = "demo_not_ready"
    title = "La demo todavía no tiene sus documentos. Inténtalo más tarde."
    status = 503
