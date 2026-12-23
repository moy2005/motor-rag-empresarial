"""Datos extremos para mirar cada pantalla: todo lo que el sistema acepta, en su tamaño máximo.

Nombres sin un solo espacio, otros alfabetos, HTML pegado, cientos de filas y una persona que
acaba de llegar y no tiene nada. Se escribe directo en la base de pruebas, porque subir cientos
de documentos tardaría minutos; lo que se pregunta y se cita sí entra por la aplicación.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from hashlib import sha256
from uuid import UUID

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import Client
from django.utils import timezone

from motor_rag.access.models import Department, Membership
from motor_rag.ai.models import AICall
from motor_rag.audit.models import AuditEvent
from motor_rag.chat.models import Conversation
from motor_rag.identity.models import Invitation, User, UserSession
from motor_rag.ingestion.models import IngestionJob
from motor_rag.library.models import (
    Document,
    DocumentGrant,
    DocumentTag,
    DocumentVersion,
    FileBlob,
    Tag,
)
from tests.integration.library.support import PASSWORD

ADMIN = "extrema"
NEWCOMER = "nueva"


def unbroken(length: int, seed: str = "Anticonstitucionalidad") -> str:
    """Una sola palabra: el navegador no tiene dónde partirla."""
    return (seed * (length // len(seed) + 1))[:length]


def wordy(length: int, seed: str = "Lineamientos generales para la comprobación de gastos ") -> str:
    return (seed * (length // len(seed) + 1))[:length].strip()


NAMES = (
    "A",
    unbroken(150, "Wolfeschlegelsteinhausenbergerdorff"),
    wordy(150, "María de los Ángeles Guadalupe Fernández-Villaseñor y Montes de Oca "),
    "<b>Ana</b> <script>alert(1)</script>",
    "محمد عبد الرحمن بن خالد الأنصاري",
    "王小明",
    "👩🏽‍💻 Ñoño «Pepe» O'Hara & Hijos",
)
TITLES = (
    unbroken(200),
    wordy(200),
    "Ñ",
    '<img src=x onerror=alert(1)> & «comillas» "dobles"',
    "سياسة الإجازات السنوية للموظفين 2026",
    "员工年假制度",
    "https://intranet.ejemplo.test/" + unbroken(150, "politicas-de-viaje/2026/"),
    "📄📄📄 Contrato_FINAL_v2_(corregido)_AHORA-SI.pdf.pdf",
)
# El texto que se pregunta y se cita: una palabra enorme, una ruta larga y una tabla ancha.
LONG_WORD = unbroken(180, "hexakosioihexekontahexafobia")
FACT = f"El código extremo es {LONG_WORD} y vence en 45 días hábiles."
QUESTION = "¿En cuántos días hábiles vence el código extremo?"
COLUMNS = 12
WIDE_TABLE = "\n".join(
    [
        "| " + " | ".join(f"Concepto número {n}" for n in range(COLUMNS)) + " |",
        "|" + " --- |" * COLUMNS,
        "| Hospedaje nacional | " + " | ".join(["$1,234,567,890.00 MXN"] * (COLUMNS - 1)) + " |",
        f"| {unbroken(120, 'transoceánico')} | " + " | ".join(["—"] * (COLUMNS - 1)) + " |",
    ]
)
TABLE_QUESTION = "¿Cuánto es el hospedaje nacional por concepto?"
MARKDOWN = f"""# {unbroken(80)}

{FACT}

## Tabla de hospedaje nacional

{WIDE_TABLE}

Más información en https://intranet.ejemplo.test/{unbroken(160, "ruta-larga/")}
"""


@contextmanager
def owner_sees_everything() -> Iterator[None]:
    """El dueño de las tablas también está sujeto a RLS: se le libera solo mientras siembra."""
    tables = (
        "document", "document_version", "document_grant", "document_tag",
        "ingestion_job", "conversation",
    )  # fmt: skip
    with connection.cursor() as cursor:
        for table in tables:
            cursor.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        try:
            yield
        finally:
            for table in tables:
                cursor.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")


def signed_in(name: str) -> Client:
    client = Client(HTTP_HOST="localhost")
    client.post("/entrar/", {"email": f"{name}@prueba.test", "password": PASSWORD})
    return client


def seed() -> dict[str, str]:
    """Crea todo y devuelve la dirección de cada pantalla que depende de un dato."""
    now = timezone.now()
    admin = User.objects.create_user(
        f"{ADMIN}@prueba.test", NAMES[1], PASSWORD, platform_role="admin"
    )
    User.objects.create_user(f"{NEWCOMER}@prueba.test", "A", PASSWORD)
    crowd = User.objects.bulk_create(
        User(
            email=f"{unbroken(50, 'correo.largo.')}.{n}@{'subdominio.' * 12}ejemplo.test"
            if n % 3 == 0
            else f"p{n}@prueba.test",
            full_name=NAMES[n % len(NAMES)],
            password="!",
            is_active=n % 5 != 0,
        )
        for n in range(120)
    )
    Invitation.objects.bulk_create(
        Invitation(
            email=f"{unbroken(60, 'invitada')}{n}@ejemplo.test",
            full_name=NAMES[n % len(NAMES)],
            token_hash=sha256(str(n).encode()).hexdigest(),
            invited_by=admin,
            expires_at=now + timedelta(days=n - 2),
        )
        for n in range(8)
    )
    departments = Department.objects.bulk_create(
        Department(name=f"{name[: 80 - 3]} {n}", slug=f"extremo-{n}", archived_at=archived)
        for n in range(40)
        for name in [TITLES[n % len(TITLES)]]
        for archived in [now if n % 13 == 12 else None]
    )
    main = departments[0]
    Membership.objects.bulk_create(
        [Membership(user=admin, department=d, role="manager") for d in departments]
        + [
            Membership(user=u, department=main, role=("reader", "editor", "manager")[n % 3])
            for n, u in enumerate(crowd)
        ]
    )
    monster = documents(admin, departments, crowd)
    activity(admin, crowd)
    return {"department": str(main.id), "monster": str(monster), **answered(main)}


def documents(admin: User, departments: list[Department], crowd: list[User]) -> UUID:
    now = timezone.now()
    digest = sha256(b"extremo").hexdigest()
    blob = FileBlob.objects.create(
        sha256=digest,
        storage_key=f"{digest[:2]}/{digest}",
        size_bytes=52_428_800,
        mime_type="application/pdf",
        page_count=12_345,
    )
    tags = Tag.objects.bulk_create(
        Tag(name=f"{(unbroken(37, 'etiqueta') if n % 2 else wordy(36, 'muy larga ')).strip()}{n}")
        for n in range(10)
    )
    states = ("ready", "processing", "failed")
    with owner_sees_everything():
        rows = Document.objects.bulk_create(
            Document(
                title=TITLES[n % len(TITLES)],
                department=departments[n % 5],
                visibility=("department", "organization", "restricted")[n % 3],
                created_by=admin,
                archived_at=now if n % 10 == 9 else None,
            )
            for n in range(130)
        )
        versions = [
            DocumentVersion(
                document=row,
                file_blob=blob,
                version_number=number,
                original_filename=f"{unbroken(251, 'Archivo_sin_espacios_')}.pdf",
                status=(state := states[0] if last else states[(n + number) % 3]),
                is_active=last,
                status_detail=wordy(300, "No se pudo leer. ") if state == "failed" else "",
                uploaded_by=crowd[number % len(crowd)],
            )
            for n, row in enumerate(rows)
            for total in [40 if n == 0 else 1]
            for number in range(1, total + 1)
            for last in [number == total and n % 3 == 0]
        ]
        DocumentVersion.objects.bulk_create(versions)
        monster = rows[0]
        DocumentTag.objects.bulk_create(
            DocumentTag(document=row, tag=tag) for row in rows[:20] for tag in tags
        )
        DocumentGrant.objects.bulk_create(
            [
                DocumentGrant(
                    document=monster,
                    user=u,
                    granted_by=admin,
                    expires_at=now + timedelta(days=n - 10) if n % 2 else None,
                )
                for n, u in enumerate(crowd[:30])
            ]
            + [DocumentGrant(document=monster, department=d, granted_by=admin)
               for d in departments[1:9]]
        )  # fmt: skip
        stages = ("queued", "extracting", "embedding", "failed", "failed", "failed")
        causes = ("ai_quota", "unreadable_pdf", "too_many_attempts", "ai_bad_response")
        IngestionJob.objects.bulk_create(
            IngestionJob(
                version=version,
                stage=(stage := stages[n % len(stages)]),
                error_code=causes[n % len(causes)] if stage == "failed" else "",
                requested_by=admin,
                lease_until=now - timedelta(days=400) if n % 2 else None,
                finished_at=now if stage == "failed" else None,
            )
            for n, version in enumerate(v for v in versions if not v.is_active)
        )
        Conversation.objects.bulk_create(
            Conversation(user=admin, title=TITLES[n % len(TITLES)][:80]) for n in range(150)
        )
    return monster.id


def activity(admin: User, crowd: list[User]) -> None:
    now = timezone.now()
    AICall.objects.bulk_create(
        AICall(
            created_at=now - timedelta(hours=7 * n),
            user_id=(admin, *crowd)[n % 121].id,
            purpose=("search.query", "chat.answer", "chat.sentences")[n % 3],
            model=("@cf/baai/bge-m3", f"@cf/{unbroken(70, 'modelo-de-nombre-largo-')}")[n % 2],
            reserved=30,
            neurons=987_654_321.123 if n % 50 == 0 else 12.5,
            input_tokens=2_000_000_000,
            output_tokens=2_000_000_000,
        )
        for n in range(300)
    )
    AuditEvent.objects.bulk_create(
        AuditEvent(
            created_at=now - timedelta(minutes=n),
            actor_id=(admin, *crowd)[n % 121].id,
            action=("library.document_uploaded", unbroken(80, "modulo.accion_larga_"))[n % 2],
            object_type="document",
            object_id=unbroken(64, "0123456789abcdef"),
            metadata={"motivo": unbroken(400), "lista": list(range(80)), "nota": wordy(300)},
            ip="2001:0db8:85a3:0000:0000:8a2e:0370:7334",
        )
        for n in range(120)
    )
    UserSession.objects.bulk_create(
        UserSession(
            session_key=f"extrema{n}",
            session_data="",
            expire_date=now + timedelta(days=1),
            user=admin,
            ip="2001:0db8:85a3:0000:0000:8a2e:0370:7334",
            user_agent=unbroken(200, "Mozilla/5.0(NavegadorRarisimo)"),
        )
        for n in range(25)
    )


def answered(department: Department) -> dict[str, str]:
    """Sube el documento, pregunta tres veces y devuelve la conversación, por la aplicación."""
    client = signed_in(ADMIN)
    sent = client.post(
        "/biblioteca/subir/",
        {
            "file": SimpleUploadedFile("extremo.md", MARKDOWN.encode()),
            "department": str(department.id),
            "visibility": "department",
            "title": unbroken(200, "Documento"),
        },
    )
    assert sent.status_code == 302, sent.content.decode()[:2000]
    first = client.post("/preguntar/", {"pregunta": QUESTION})
    assert first.status_code == 302
    conversation = first["Location"].partition("#")[0]
    for question in (TABLE_QUESTION, unbroken(500, "¿pregunta-sin-espacios?")):
        assert client.post(conversation, {"pregunta": question}).status_code == 302
    return {"conversation": conversation, "read": sent["Location"]}


def give_back_the_quota() -> None:
    """Sin esto, las pruebas que siguen encuentran agotada la cuota de IA de hoy."""
    AICall.objects.all().delete()
