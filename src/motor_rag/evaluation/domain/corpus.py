"""Corpus ficticio de evaluación: organización, documentos fuente y preguntas de referencia.

Todo vive en `evals/` como texto. Aquí solo se interpreta y se revisa que sea coherente; leer los
archivos y fabricar PDF o Word es de la infraestructura.

Documento fuente: encabezado TOML entre líneas `+++` y cuerpo con un Markdown reducido.
- `# ` y `## ` son títulos; `- ` son viñetas; líneas con `|` forman una tabla.
- `<<<página>>>` empieza una página nueva; `<<<columnas>>>`, al inicio de una página, la reparte
  en dos columnas.
"""

import re
import tomllib
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any

PAGE_BREAK = "<<<página>>>"
COLUMNS = "<<<columnas>>>"
ROLES = frozenset({"reader", "editor", "manager"})
VISIBILITIES = frozenset({"department", "organization", "restricted"})
_SEPARATOR = re.compile(r"^\|?\s*:?-{3,}")


class CorpusError(ValueError):
    """El corpus o las preguntas no son coherentes."""


class Format(StrEnum):
    PDF = "pdf"
    DOCX = "docx"
    MARKDOWN = "markdown"
    # Solo imágenes de las páginas, como un escaneo: se leen con OCR.
    SCANNED = "escaneado"

    @property
    def has_pages(self) -> bool:
        """Si la página esperada se puede comprobar: Word depende de LibreOffice."""
        return self in {Format.PDF, Format.SCANNED, Format.MARKDOWN}


class Kind(StrEnum):
    DIRECT = "directa"
    SYNONYM = "sinonimo"
    CODE = "codigo"
    MULTI = "varias"
    UNANSWERABLE = "sin_respuesta"
    FORBIDDEN = "sin_permiso"

    @property
    def should_abstain(self) -> bool:
        return self in {Kind.UNANSWERABLE, Kind.FORBIDDEN}


def normalize(text: str) -> str:
    """Espacios y saltos de línea colapsados: así se comparan fuente y texto extraído."""
    return " ".join(text.split())


@dataclass(frozen=True, slots=True)
class Block:
    kind: str  # h1, h2, p, li, table
    text: str = ""
    rows: tuple[tuple[str, ...], ...] = ()

    def units(self) -> Iterator[str]:
        """Trozos de texto que se leen seguidos: un párrafo, o una celda de una tabla."""
        if self.kind == "table":
            for row in self.rows:
                yield from row
        else:
            yield self.text


@dataclass(frozen=True, slots=True)
class SourcePage:
    blocks: tuple[Block, ...]
    columns: bool = False

    def contains(self, evidence: str) -> bool:
        wanted = normalize(evidence)
        return any(wanted in normalize(unit) for block in self.blocks for unit in block.units())


@dataclass(frozen=True, slots=True)
class SourceDocument:
    code: str
    title: str
    department: str
    visibility: str
    format: Format
    uploader: str
    shared_with: tuple[str, ...]
    pages: tuple[SourcePage, ...]
    markdown: str

    @property
    def filename(self) -> str:
        extension = {Format.DOCX: "docx", Format.MARKDOWN: "md"}.get(self.format, "pdf")
        return f"{self.code}.{extension}"


@dataclass(frozen=True, slots=True)
class Department:
    key: str
    name: str


@dataclass(frozen=True, slots=True)
class Person:
    key: str
    name: str
    email: str
    roles: tuple[tuple[str, str], ...]  # (departamento, rol)

    def role_in(self, department: str) -> str | None:
        return dict(self.roles).get(department)


@dataclass(frozen=True, slots=True)
class Organization:
    company: str
    departments: tuple[Department, ...]
    people: tuple[Person, ...]

    def person(self, key: str) -> Person | None:
        return next((p for p in self.people if p.key == key), None)

    def department(self, key: str) -> Department | None:
        return next((d for d in self.departments if d.key == key), None)

    def for_demo(self) -> "Organization":
        """Los departamentos sin «(eval)», que solo evita choques con los del entorno local."""
        named = (replace(d, name=d.name.removesuffix(" (eval)")) for d in self.departments)
        return replace(self, departments=tuple(named))


@dataclass(frozen=True, slots=True)
class Expectation:
    document: str
    evidence: str
    page: int | None = None


@dataclass(frozen=True, slots=True)
class Question:
    id: str
    kind: Kind
    asker: str
    text: str
    expected: tuple[Expectation, ...] = ()
    forbidden: tuple[str, ...] = ()

    @property
    def relevant(self) -> frozenset[str]:
        return frozenset(item.document for item in self.expected)


# --- Lectura ------------------------------------------------------------------------------------


def _table(fields: dict[str, Any], key: str, kind: type, where: str) -> Any:
    value = fields.get(key)
    if not isinstance(value, kind):
        raise CorpusError(f"{where}: falta «{key}» o no es {kind.__name__}")
    return value


def parse_organization(text: str) -> Organization:
    data = tomllib.loads(text)
    departments = tuple(
        Department(key=_table(d, "clave", str, "departamento"), name=_table(d, "nombre", str, "x"))
        for d in data.get("departamento", [])
    )
    people = []
    for item in data.get("persona", []):
        key = _table(item, "clave", str, "persona")
        roles = tuple((str(d), str(r)) for d, r in dict(item.get("roles", {})).items())
        people.append(
            Person(
                key=key,
                name=_table(item, "nombre", str, key),
                email=_table(item, "correo", str, key),
                roles=roles,
            )
        )
    return Organization(
        company=_table(data, "empresa", str, "organización"),
        departments=departments,
        people=tuple(people),
    )


def _blocks(lines: list[str]) -> tuple[Block, ...]:
    blocks: list[Block] = []
    paragraph: list[str] = []
    table: list[tuple[str, ...]] = []

    def flush() -> None:
        if paragraph:
            blocks.append(Block("p", " ".join(paragraph)))
            paragraph.clear()
        if table:
            blocks.append(Block("table", rows=tuple(table)))
            table.clear()

    for raw in lines:
        line = raw.strip()
        if not line:
            flush()
        elif line.startswith("|"):
            if paragraph:
                flush()
            if not _SEPARATOR.match(line):
                table.append(tuple(cell.strip() for cell in line.strip("|").split("|")))
        elif line.startswith(("# ", "## ", "- ")):
            flush()
            kind = {"# ": "h1", "##": "h2", "- ": "li"}[line[:2]]
            blocks.append(Block(kind, line.split(" ", 1)[1].strip()))
        else:
            if table:
                flush()
            paragraph.append(line)
    flush()
    return tuple(blocks)


def parse_document(text: str, name: str) -> SourceDocument:
    parts = text.split("+++")
    if len(parts) < 3 or parts[0].strip():
        raise CorpusError(f"{name}: falta el encabezado entre líneas +++")
    fields = tomllib.loads(parts[1])
    body = "+++".join(parts[2:]).strip("\n")
    pages = []
    for chunk in body.split(PAGE_BREAK):
        lines = chunk.strip("\n").splitlines()
        columns = bool(lines) and lines[0].strip() == COLUMNS
        if columns:
            lines = lines[1:]
        pages.append(SourcePage(blocks=_blocks(lines), columns=columns))
    markdown = "\n".join(
        line for line in body.splitlines() if line.strip() not in {PAGE_BREAK, COLUMNS}
    )
    try:
        format_ = Format(_table(fields, "formato", str, name))
    except ValueError as error:
        raise CorpusError(f"{name}: formato desconocido") from error
    return SourceDocument(
        code=_table(fields, "codigo", str, name),
        title=_table(fields, "titulo", str, name),
        department=_table(fields, "departamento", str, name),
        visibility=_table(fields, "visibilidad", str, name),
        format=format_,
        uploader=_table(fields, "sube", str, name),
        shared_with=tuple(str(key) for key in fields.get("compartir", [])),
        pages=tuple(pages),
        markdown=markdown + "\n",
    )


def parse_questions(text: str) -> tuple[Question, ...]:
    questions = []
    for item in tomllib.loads(text).get("pregunta", []):
        key = _table(item, "id", str, "pregunta")
        try:
            kind = Kind(_table(item, "tipo", str, key))
        except ValueError as error:
            raise CorpusError(f"{key}: tipo desconocido") from error
        expected = tuple(
            Expectation(
                document=_table(e, "documento", str, key),
                evidence=_table(e, "evidencia", str, key),
                page=e.get("pagina"),
            )
            for e in item.get("esperado", [])
        )
        questions.append(
            Question(
                id=key,
                kind=kind,
                asker=_table(item, "persona", str, key),
                text=_table(item, "texto", str, key),
                expected=expected,
                forbidden=tuple(str(code) for code in item.get("prohibido", [])),
            )
        )
    return tuple(questions)


# --- Coherencia ---------------------------------------------------------------------------------


def can_read(person: Person, document: SourceDocument) -> bool:
    """La regla de lectura de la política (`ReadFilter`), en pequeño, para revisar las
    preguntas sin base. Un restringido solo se lee con acceso explícito; quien lo sube
    recibe uno al subirlo. La prueba de integración la confirma contra la base real."""
    if person.key in document.shared_with or (
        document.visibility == "restricted" and person.key == document.uploader
    ):
        return True
    if document.visibility == "organization":
        return True
    return document.visibility == "department" and person.role_in(document.department) is not None


def _check_documents(organization: Organization, documents: Iterable[SourceDocument]) -> list[str]:
    problems = []
    seen: set[str] = set()
    titles: set[str] = set()
    for doc in documents:
        if doc.code in seen:
            problems.append(f"{doc.code}: código repetido")
        seen.add(doc.code)
        # La evaluación reconoce cada resultado por su título y su departamento.
        if doc.title in titles:
            problems.append(f"{doc.code}: título repetido «{doc.title}»")
        titles.add(doc.title)
        if organization.department(doc.department) is None:
            problems.append(f"{doc.code}: departamento desconocido «{doc.department}»")
        if doc.visibility not in VISIBILITIES:
            problems.append(f"{doc.code}: visibilidad desconocida «{doc.visibility}»")
        uploader = organization.person(doc.uploader)
        if uploader is None or uploader.role_in(doc.department) not in {"editor", "manager"}:
            problems.append(f"{doc.code}: «{doc.uploader}» no puede subir a {doc.department}")
        if doc.shared_with and doc.visibility != "restricted":
            problems.append(f"{doc.code}: solo se comparten documentos restringidos")
        problems += [
            f"{doc.code}: no existe la persona «{key}»"
            for key in doc.shared_with
            if organization.person(key) is None
        ]
        if doc.format is Format.MARKDOWN and len(doc.pages) > 1:
            problems.append(f"{doc.code}: un Markdown es una sola página")
    return problems


def _check_question(
    question: Question, organization: Organization, documents: dict[str, SourceDocument]
) -> list[str]:
    problems = []
    asker = organization.person(question.asker)
    if asker is None:
        return [f"{question.id}: no existe la persona «{question.asker}»"]
    if question.kind.should_abstain and question.expected:
        problems.append(f"{question.id}: una pregunta {question.kind} no espera documentos")
    if not question.kind.should_abstain and not question.expected:
        problems.append(f"{question.id}: falta el documento esperado")
    if question.kind is Kind.MULTI and len(question.relevant) < 2:
        problems.append(f"{question.id}: «varias» necesita al menos dos documentos")
    if question.kind is Kind.FORBIDDEN and not question.forbidden:
        problems.append(f"{question.id}: «sin_permiso» necesita el documento prohibido")
    for item in question.expected:
        doc = documents.get(item.document)
        if doc is None:
            problems.append(f"{question.id}: no existe {item.document}")
            continue
        if not can_read(asker, doc):
            problems.append(f"{question.id}: {asker.key} no puede leer {doc.code}")
        if item.page is not None and not doc.format.has_pages:
            problems.append(f"{question.id}: {doc.code} es Word; no lleva página")
        if item.page is not None and not 1 <= item.page <= len(doc.pages):
            problems.append(f"{question.id}: {doc.code} no tiene página {item.page}")
            continue
        pages = [doc.pages[item.page - 1]] if item.page else list(doc.pages)
        if not any(page.contains(item.evidence) for page in pages):
            problems.append(f"{question.id}: la evidencia no está en {doc.code} p. {item.page}")
    for code in question.forbidden:
        doc = documents.get(code)
        if doc is None:
            problems.append(f"{question.id}: no existe {code}")
        elif can_read(asker, doc):
            problems.append(f"{question.id}: {asker.key} sí puede leer {code}")
    return problems


def check(
    organization: Organization,
    documents: Iterable[SourceDocument],
    questions: Iterable[Question],
) -> list[str]:
    """Lista de problemas; vacía si el corpus es coherente."""
    documents = tuple(documents)
    by_code = {doc.code: doc for doc in documents}
    problems = _check_documents(organization, documents)
    ids: set[str] = set()
    for question in questions:
        if question.id in ids:
            problems.append(f"{question.id}: id repetido")
        ids.add(question.id)
        problems += _check_question(question, organization, by_code)
    return problems
