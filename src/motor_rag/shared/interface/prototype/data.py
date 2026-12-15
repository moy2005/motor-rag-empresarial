"""Datos ficticios del prototipo de la fase 2.

Organización, personas y documentos inventados. No representan a ninguna
organización real y se rotulan como ficticios en pantalla.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class Page:
    number: int
    heading: str
    paragraphs: tuple[str, ...]
    evidence: str = ""  # fragmento exacto a resaltar dentro de algún párrafo


@dataclass(frozen=True, slots=True)
class Document:
    folio: str
    title: str
    department: str
    visibility: str  # organizacion | departamento | restringido
    version: int
    pages: int
    updated: str
    status: str  # listo | procesando | cola | error | aviso
    status_detail: str = ""
    progress: int = 0
    size: str = ""
    owner: str = ""
    content: dict[int, Page] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Source:
    n: int
    folio: str
    page: int
    loc: str


DEPARTMENTS = ("Recursos Humanos", "Legal", "Finanzas", "Operaciones", "Calidad", "Dirección")

VISIBILITY = {
    "organizacion": "Toda la organización",
    "departamento": "Solo el departamento",
    "restringido": "Restringido",
}

STATUS = {
    "listo": ("ok", "Listo"),
    "procesando": ("progress", "Procesando"),
    "cola": ("neutral", "En cola"),
    "error": ("err", "No se pudo procesar"),
    "aviso": ("warn", "Listo con avisos"),
}

_RH014 = {
    13: Page(
        13,
        "Capítulo III. De las vacaciones",
        (
            "Artículo 12. Las disposiciones de este capítulo aplican a todo el personal con "
            "contrato por tiempo indeterminado o determinado mayor a un año.",
            "Artículo 13. Las vacaciones se otorgan conforme a la antigüedad del personal y no "
            "podrán compensarse con una remuneración, salvo al término de la relación laboral.",
        ),
    ),
    14: Page(
        14,
        "Capítulo III. De las vacaciones",
        (
            "Artículo 14. El personal con tres años de antigüedad tiene derecho a dieciséis días "
            "hábiles de vacaciones al año, que se incrementarán en dos días por cada año "
            "subsecuente hasta llegar a veinte.",
            "Artículo 15. El periodo vacacional podrá dividirse a petición de la persona "
            "trabajadora, siempre que uno de los periodos sea de al menos doce días continuos.",
            "Artículo 16. Los días de vacaciones no disfrutados en el año podrán acumularse "
            "hasta por un periodo adicional, con autorización del titular del área.",
        ),
        evidence=(
            "El personal con tres años de antigüedad tiene derecho a dieciséis días hábiles de "
            "vacaciones al año"
        ),
    ),
    15: Page(
        15,
        "Capítulo IV. De los permisos",
        (
            "Artículo 17. Los permisos con goce de sueldo se autorizarán por el titular del área "
            "conforme a lo dispuesto en el presente capítulo.",
            "Artículo 18. Los permisos por cuidados de familiares directos se otorgarán hasta por "
            "cinco días hábiles al año.",
        ),
    ),
}

_RH022 = {
    6: Page(
        6,
        "Sección 2.4. Solicitud de vacaciones",
        (
            "2.4.1. Las solicitudes de vacaciones deberán presentarse con al menos quince días "
            "naturales de anticipación, mediante el formato RH-F03 firmado por el jefe inmediato.",
            "2.4.2. Recursos Humanos confirmará por correo la autorización en un plazo no mayor "
            "a tres días hábiles.",
        ),
        evidence=(
            "deberán presentarse con al menos quince días naturales de anticipación, mediante el "
            "formato RH-F03 firmado por el jefe inmediato"
        ),
    ),
}

DOCUMENTS: tuple[Document, ...] = (
    Document(
        "RH-014",
        "Política de Recursos Humanos 2026",
        "Recursos Humanos",
        "organizacion",
        3,
        32,
        "12/12/2026",
        "listo",
        size="1.8 MB",
        owner="Laura Méndez",
        content=_RH014,
    ),
    Document(
        "RH-022",
        "Manual de procedimientos de RH",
        "Recursos Humanos",
        "organizacion",
        2,
        48,
        "28/11/2026",
        "listo",
        size="3.1 MB",
        owner="Laura Méndez",
        content=_RH022,
    ),
    Document(
        "RH-031",
        "Reglamento interior de trabajo",
        "Recursos Humanos",
        "organizacion",
        1,
        26,
        "14/12/2026",
        "procesando",
        "Leyendo la página 16 de 26",
        progress=62,
        size="2.2 MB",
        owner="Laura Méndez",
    ),
    Document(
        "LEG-003",
        "Contrato marco de prestación de servicios",
        "Legal",
        "departamento",
        4,
        18,
        "09/12/2026",
        "listo",
        size="640 KB",
        owner="Jorge Salas",
    ),
    Document(
        "LEG-011",
        "Aviso de privacidad integral",
        "Legal",
        "organizacion",
        2,
        6,
        "02/12/2026",
        "listo",
        size="220 KB",
        owner="Jorge Salas",
    ),
    Document(
        "LEG-019",
        "Acuerdo de confidencialidad con proveedores",
        "Legal",
        "restringido",
        1,
        9,
        "14/12/2026",
        "error",
        "El PDF está protegido con contraseña. Quítala y vuelve a subirlo.",
        size="410 KB",
        owner="Jorge Salas",
    ),
    Document(
        "FIN-007",
        "Lineamientos de viáticos y gastos de viaje",
        "Finanzas",
        "organizacion",
        5,
        14,
        "30/11/2026",
        "listo",
        size="900 KB",
        owner="Patricia Lara",
    ),
    Document(
        "FIN-012",
        "Formato MX-409 de comprobación de viáticos",
        "Finanzas",
        "organizacion",
        1,
        2,
        "14/12/2026",
        "cola",
        "Esperando turno",
        size="120 KB",
        owner="Patricia Lara",
    ),
    Document(
        "OPE-021",
        "Protocolo de atención en recepción",
        "Operaciones",
        "departamento",
        2,
        11,
        "21/11/2026",
        "aviso",
        "3 páginas son imágenes sin texto y no se pueden citar.",
        size="5.4 MB",
        owner="Raúl Ortiz",
    ),
    Document(
        "OPE-030",
        "Manual de seguridad e higiene",
        "Operaciones",
        "organizacion",
        3,
        64,
        "05/11/2026",
        "listo",
        size="7.9 MB",
        owner="Raúl Ortiz",
    ),
    Document(
        "CAL-002",
        "Procedimiento de control de documentos",
        "Calidad",
        "departamento",
        6,
        12,
        "18/10/2026",
        "listo",
        size="480 KB",
        owner="Sofía Treviño",
    ),
    Document(
        "DIR-001",
        "Código de ética 2026",
        "Dirección",
        "organizacion",
        1,
        20,
        "15/01/2026",
        "listo",
        size="1.1 MB",
        owner="Dirección General",
    ),
)

BY_FOLIO = {d.folio: d for d in DOCUMENTS}

SOURCES: tuple[Source, ...] = (
    Source(1, "RH-014", 14, "Artículo 14"),
    Source(2, "RH-022", 6, "Sección 2.4.1"),
)

HISTORY = {
    "Hoy": ("Vacaciones al tercer año", "Comprobación de viáticos"),
    "Ayer": ("Horario de recepción", "Renovación de contrato"),
    "Esta semana": (
        "Aviso de privacidad para clientes",
        "Uso de equipo de protección",
        "Permiso por paternidad",
        "Reembolso de gastos médicos",
    ),
    "Este mes": (
        "Días festivos de 2027",
        "Política de trabajo remoto",
        "Proceso de baja voluntaria",
        "Requisitos para la prima vacacional",
        "Horario de diciembre",
        "Capacitación obligatoria",
    ),
    "Noviembre": (
        "Aguinaldo proporcional",
        "Préstamos al personal",
        "Código de vestimenta",
        "Evaluación de desempeño anual",
        "Seguro de vida",
    ),
}

PERSON = {"name": "Ana Ruiz", "area": "RH", "area_name": "Recursos Humanos"}

VERSIONS = (
    (
        3,
        "12/12/2026",
        "Laura Méndez",
        "Actualiza los días de vacaciones conforme a la reforma 2026.",
    ),
    (2, "03/02/2026", "Laura Méndez", "Agrega el capítulo de trabajo a distancia."),
    (1, "10/01/2025", "Carlos Peña", "Primera publicación."),
)

ACCESS = (
    ("Toda la organización", "Puede leer y preguntar", "organizacion"),
    ("Recursos Humanos", "Puede editar y publicar versiones", "departamento"),
)

PROCESSING = (
    ("ok", "Recibido", "1.8 MB, 32 páginas", "12/12/2026 09:14"),
    ("ok", "Texto extraído", "32 de 32 páginas con texto", "12/12/2026 09:14"),
    ("ok", "Dividido en pasajes", "214 pasajes", "12/12/2026 09:15"),
    ("ok", "Indexado para búsqueda", "214 de 214", "12/12/2026 09:16"),
    ("ok", "Publicado", "Versión 3 reemplaza a la 2", "12/12/2026 09:16"),
)
