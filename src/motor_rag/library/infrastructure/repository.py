from uuid import UUID

from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from motor_rag.access.api import ListFilter, Visibility
from motor_rag.library.application.ports import NewDocument
from motor_rag.library.domain.documents import DocumentRow, DocumentSummary
from motor_rag.library.domain.files import FileFacts, FileKind
from motor_rag.library.infrastructure.models import (
    Document,
    DocumentGrant,
    DocumentVersion,
    FileBlob,
)


def _kind(mime_type: str | None) -> str:
    kind = FileKind.from_mime_type(mime_type or "")
    return kind.value if kind else ""


def visible_q(visible: ListFilter) -> Q:
    """`ListFilter` traducido a SQL: la primera barrera. RLS repite la misma regla."""
    read = visible.read
    if read.user_id is None:
        return Q(pk__in=[])
    current = Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())
    grants = DocumentGrant.objects.filter(current, document=OuterRef("pk"))
    readable = Q(archived_at__isnull=True) & (
        Q(visibility=Visibility.ORGANIZATION.value)
        | Q(visibility=Visibility.DEPARTMENT.value, department_id__in=read.department_ids)
        | Q(Exists(grants.filter(user_id=read.user_id)))
        | Q(Exists(grants.filter(department_id__in=read.department_ids)))
    )
    return readable | Q(department_id__in=visible.managed_department_ids)


class DjangoLibrary:
    """Siempre se usa dentro de `acting_as`: la base aplica RLS a cada consulta."""

    def blob_key(self, sha256: str) -> str | None:
        key: str | None = (
            FileBlob.objects.filter(sha256=sha256).values_list("storage_key", flat=True).first()
        )
        return key

    def add_blob(self, facts: FileFacts, storage_key: str) -> None:
        FileBlob.objects.get_or_create(
            sha256=facts.sha256,
            defaults={
                "storage_key": storage_key,
                "size_bytes": facts.size_bytes,
                "mime_type": facts.kind.mime_type,
                "page_count": facts.page_count,
            },
        )

    def create_document(self, new: NewDocument, facts: FileFacts) -> DocumentSummary:
        document = Document.objects.create(
            title=new.title,
            department_id=new.department_id,
            visibility=new.visibility.value,
            created_by_id=new.created_by,
        )
        DocumentVersion.objects.create(
            document=document,
            file_blob=FileBlob.objects.get(sha256=facts.sha256),
            version_number=1,
            original_filename=new.original_filename,
            is_active=True,
            uploaded_by_id=new.created_by,
        )
        return DocumentSummary(
            id=document.id,
            title=document.title,
            department_id=new.department_id,
            visibility=document.visibility,
            created_at=document.created_at,
        )

    def grant_user(self, document_id: UUID, user_id: UUID, granted_by: UUID) -> None:
        DocumentGrant.objects.get_or_create(
            document_id=document_id, user_id=user_id, defaults={"granted_by_id": granted_by}
        )

    def recent(self, visible: ListFilter, limit: int) -> list[DocumentRow]:
        active = DocumentVersion.objects.filter(document=OuterRef("pk"), is_active=True)
        rows = (
            Document.objects.filter(visible_q(visible), archived_at__isnull=True)
            .annotate(
                mime_type=active.values("file_blob__mime_type")[:1],
                size_bytes=active.values("file_blob__size_bytes")[:1],
                page_count=active.values("file_blob__page_count")[:1],
            )
            .order_by("-created_at", "-id")[:limit]
        )
        return [
            DocumentRow(
                id=row.id,
                title=row.title,
                department_id=row.department_id,
                visibility=row.visibility,
                kind=_kind(row.mime_type),
                size_bytes=row.size_bytes or 0,
                page_count=row.page_count,
                created_at=row.created_at,
            )
            for row in rows
        ]
