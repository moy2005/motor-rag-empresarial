from datetime import datetime
from typing import Any
from uuid import UUID

from django.db.models import Exists, Max, OuterRef, Q
from django.db.models.expressions import RawSQL
from django.db.models.functions import Lower
from django.utils import timezone

from motor_rag.access.api import DocumentFacts, ListFilter, ReadFilter, Visibility
from motor_rag.audit.api import sum_events
from motor_rag.library.application.ports import NewDocument
from motor_rag.library.domain.documents import (
    Actions,
    DocumentDetail,
    DocumentRow,
    DocumentSearch,
    DocumentSummary,
    Download,
    GrantRow,
    VersionRow,
    VersionStatus,
)
from motor_rag.library.domain.files import FileFacts, FileKind, UploadUse
from motor_rag.library.infrastructure.models import (
    Document,
    DocumentGrant,
    DocumentTag,
    DocumentVersion,
    FileBlob,
    FileDeletion,
    Tag,
)


def _kind(mime_type: str | None) -> str:
    kind = FileKind.from_mime_type(mime_type or "")
    return kind.value if kind else ""


def _criteria_q(criteria: DocumentSearch) -> Q:
    q = Q()
    if criteria.text:
        tagged = DocumentTag.objects.filter(
            document=OuterRef("pk"), tag__name__icontains=criteria.text
        )
        q &= Q(title__icontains=criteria.text) | Q(Exists(tagged))
    if criteria.department_id:
        q &= Q(department_id=criteria.department_id)
    if criteria.tag:
        q &= Q(
            Exists(
                DocumentTag.objects.filter(document=OuterRef("pk"), tag__name__iexact=criteria.tag)
            )
        )
    kind = FileKind.from_value(criteria.kind)
    if kind:
        q &= Q(mime_type=kind.mime_type)
    if criteria.visibility in {v.value for v in Visibility}:
        q &= Q(visibility=criteria.visibility)
    return q


def _tags_by_document(document_ids: list[UUID]) -> dict[UUID, tuple[str, ...]]:
    found: dict[UUID, list[str]] = {}
    rows = (
        DocumentTag.objects.filter(document_id__in=document_ids)
        .order_by(Lower("tag__name"))
        .values_list("document_id", "tag__name")
    )
    for document_id, name in rows:
        found.setdefault(document_id, []).append(name)
    return {key: tuple(names) for key, names in found.items()}


def readable_q(read: ReadFilter) -> Q:
    """`ReadFilter` traducido a SQL: la primera barrera. RLS repite la misma regla."""
    if read.user_id is None:
        return Q(pk__in=[])
    current = Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())
    grants = DocumentGrant.objects.filter(current, document=OuterRef("pk"))
    return Q(archived_at__isnull=True) & (
        Q(visibility=Visibility.ORGANIZATION.value)
        | Q(visibility=Visibility.DEPARTMENT.value, department_id__in=read.department_ids)
        | Q(Exists(grants.filter(user_id=read.user_id)))
        | Q(Exists(grants.filter(department_id__in=read.department_ids)))
    )


def visible_q(visible: ListFilter) -> Q:
    """`ListFilter` traducido a SQL: lo que se lee más lo que se administra."""
    if visible.read.user_id is None:
        return Q(pk__in=[])
    return readable_q(visible.read) | Q(department_id__in=visible.managed_department_ids)


def readable_versions_sql(
    read: ReadFilter, department_ids: frozenset[UUID] | None = None
) -> tuple[str, tuple[Any, ...]]:
    """SQL que da los ids de las versiones activas que `read` puede leer, para usarlo dentro
    de una consulta de otro módulo (ADR 0018). Con `department_ids`, solo de esos."""
    documents = Document.objects.filter(readable_q(read), pk=OuterRef("document_id"))
    if department_ids is not None:
        documents = documents.filter(department_id__in=department_ids)
    versions = DocumentVersion.objects.filter(Exists(documents), is_active=True).values("id")
    sql, params = versions.query.sql_with_params()
    return sql, tuple(params)


def is_readable(read: ReadFilter, version_id: UUID) -> bool:
    """Si es la versión vigente de un documento que `read` puede leer."""
    documents = Document.objects.filter(readable_q(read), pk=OuterRef("document_id"))
    return DocumentVersion.objects.filter(Exists(documents), id=version_id, is_active=True).exists()


class DjangoLibrary:
    """Siempre se usa dentro de `acting_as`: la base aplica RLS a cada consulta."""

    def uploads_since(self, user_id: UUID, since: datetime) -> UploadUse:
        """De la bitácora: cuenta aunque la persona ya no pueda ver esos documentos."""
        files, size = sum_events(
            (Actions.DOCUMENT_UPLOADED, Actions.VERSION_UPLOADED),
            actor_id=user_id,
            since=since,
            key="size_bytes",
        )
        return UploadUse(files=files, size_bytes=size)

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
        version = DocumentVersion.objects.create(
            document=document,
            file_blob=FileBlob.objects.get(sha256=facts.sha256),
            version_number=1,
            original_filename=new.original_filename,
            uploaded_by_id=new.created_by,
        )
        return DocumentSummary(
            id=document.id,
            title=document.title,
            department_id=new.department_id,
            visibility=document.visibility,
            created_at=document.created_at,
            version_id=version.id,
        )

    def grant_user(self, document_id: UUID, user_id: UUID, granted_by: UUID) -> None:
        DocumentGrant.objects.get_or_create(
            document_id=document_id, user_id=user_id, defaults={"granted_by_id": granted_by}
        )

    def search(
        self,
        visible: ListFilter,
        criteria: DocumentSearch,
        limit: int,
        *,
        archived_in: frozenset[UUID] = frozenset(),
    ) -> list[DocumentRow]:
        # La activa o, mientras se procesa la primera, la última. El estado es el de la última.
        shown = DocumentVersion.objects.filter(document=OuterRef("pk")).order_by(
            "-is_active", "-version_number"
        )
        newest = DocumentVersion.objects.filter(document=OuterRef("pk")).order_by("-version_number")
        state = (
            Q(archived_at__isnull=False, department_id__in=archived_in)
            if archived_in
            else Q(archived_at__isnull=True)
        )
        documents = Document.objects.filter(visible_q(visible), state).annotate(
            mime_type=shown.values("file_blob__mime_type")[:1],
            size_bytes=shown.values("file_blob__size_bytes")[:1],
            page_count=shown.values("file_blob__page_count")[:1],
            newest_status=newest.values("status")[:1],
        )
        documents = documents.filter(_criteria_q(criteria))
        if criteria.before:
            # Los id son UUIDv7: ordenarlos es ordenar por fecha de creación.
            documents = documents.filter(id__lt=criteria.before)
        rows = list(documents.order_by("-id")[:limit])
        tags = _tags_by_document([row.id for row in rows])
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
                tags=tags.get(row.id, ()),
                status=row.newest_status or VersionStatus.READY.value,
            )
            for row in rows
        ]

    def tags_in_use(self, visible: ListFilter) -> list[str]:
        names = (
            DocumentTag.objects.filter(
                document__in=Document.objects.filter(visible_q(visible), archived_at__isnull=True)
            )
            .values_list("tag__name", flat=True)
            .distinct()
        )
        return sorted(set(names), key=str.casefold)

    def detail(
        self, document_id: UUID, now: datetime
    ) -> tuple[DocumentDetail, DocumentFacts] | None:
        document = Document.objects.filter(id=document_id).first()
        if document is None:
            return None
        current = DocumentGrant.objects.filter(document=document).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=now)
        )
        tags = tuple(
            DocumentTag.objects.filter(document=document)
            .order_by(Lower("tag__name"))
            .values_list("tag__name", flat=True)
        )
        detail = DocumentDetail(
            id=document.id,
            title=document.title,
            department_id=document.department_id,
            visibility=document.visibility,
            created_by=document.created_by_id,
            created_at=document.created_at,
            archived_at=document.archived_at,
            tags=tags,
        )
        facts = DocumentFacts(
            department_id=document.department_id,
            visibility=Visibility(document.visibility),
            archived=document.archived_at is not None,
            grant_user_ids=frozenset(
                current.filter(user__isnull=False).values_list("user_id", flat=True)
            ),
            grant_department_ids=frozenset(
                current.filter(department__isnull=False).values_list("department_id", flat=True)
            ),
        )
        return detail, facts

    def versions(self, document_id: UUID) -> list[VersionRow]:
        rows = (
            DocumentVersion.objects.filter(document_id=document_id)
            .select_related("file_blob")
            .order_by("-version_number")
        )
        return [
            VersionRow(
                id=row.id,
                number=row.version_number,
                filename=row.original_filename,
                kind=_kind(row.file_blob.mime_type),
                size_bytes=row.file_blob.size_bytes,
                page_count=row.file_blob.page_count,
                is_active=row.is_active,
                uploaded_by=row.uploaded_by_id,
                created_at=row.created_at,
                status=row.status,
                status_detail=row.status_detail,
            )
            for row in rows
        ]

    def readable_in_database(self, document_id: UUID) -> bool:
        readable = RawSQL(
            "library_document_readable(document.id, document.department_id, "
            "document.visibility, document.archived_at IS NOT NULL)",
            [],
        )
        return (
            Document.objects.filter(id=document_id).annotate(ok=readable).filter(ok=True).exists()
        )

    def download(self, document_id: UUID, version_number: int | None) -> Download | None:
        versions = DocumentVersion.objects.filter(document_id=document_id).select_related(
            "file_blob"
        )
        version = (
            versions.filter(is_active=True).first()
            if version_number is None
            else versions.filter(
                version_number=version_number, status=VersionStatus.READY.value
            ).first()
        )
        if version is None:
            return None
        return Download(
            storage_key=version.file_blob.storage_key,
            filename=version.original_filename,
            mime_type=version.file_blob.mime_type,
            size_bytes=version.file_blob.size_bytes,
            version_number=version.version_number,
        )

    def grants(self, document_id: UUID) -> list[GrantRow]:
        rows = DocumentGrant.objects.filter(document_id=document_id).order_by("created_at", "id")
        return [_grant_row(row) for row in rows]

    def add_version(
        self, document_id: UUID, facts: FileFacts, filename: str, uploaded_by: UUID
    ) -> tuple[int, UUID]:
        # Bloquea el documento: dos subidas a la vez no pueden tomar el mismo número.
        document = Document.objects.select_for_update().get(id=document_id)
        last = DocumentVersion.objects.filter(document=document).aggregate(n=Max("version_number"))
        number = (last["n"] or 0) + 1
        version = DocumentVersion.objects.create(
            document=document,
            file_blob=FileBlob.objects.get(sha256=facts.sha256),
            version_number=number,
            original_filename=filename,
            uploaded_by_id=uploaded_by,
        )
        return number, version.id

    def retry_version(self, document_id: UUID, version_number: int) -> UUID | None:
        version = (
            DocumentVersion.objects.select_for_update()
            .filter(
                document_id=document_id,
                version_number=version_number,
                status=VersionStatus.FAILED.value,
            )
            .first()
        )
        if version is None:
            return None
        DocumentVersion.objects.filter(id=version.id).update(
            status=VersionStatus.PROCESSING.value, status_detail=""
        )
        return version.id

    def rename(self, document_id: UUID, title: str) -> None:
        Document.objects.filter(id=document_id).update(title=title)

    def set_tags(self, document_id: UUID, names: tuple[str, ...]) -> None:
        tags = []
        for name in names:
            tag = Tag.objects.filter(name__iexact=name).first() or Tag.objects.create(name=name)
            tags.append(tag)
        DocumentTag.objects.filter(document_id=document_id).exclude(tag__in=tags).delete()
        existing = set(
            DocumentTag.objects.filter(document_id=document_id).values_list("tag_id", flat=True)
        )
        DocumentTag.objects.bulk_create(
            DocumentTag(document_id=document_id, tag=tag) for tag in tags if tag.id not in existing
        )

    def set_visibility(self, document_id: UUID, visibility: Visibility) -> None:
        Document.objects.filter(id=document_id).update(visibility=visibility.value)

    def grant(
        self,
        document_id: UUID,
        *,
        user_id: UUID | None,
        department_id: UUID | None,
        expires_at: datetime | None,
        granted_by: UUID,
    ) -> UUID:
        grant, _ = DocumentGrant.objects.update_or_create(
            document_id=document_id,
            user_id=user_id,
            department_id=department_id,
            defaults={"expires_at": expires_at, "granted_by_id": granted_by},
        )
        return grant.id

    def revoke(self, document_id: UUID, grant_id: UUID) -> GrantRow | None:
        grant = DocumentGrant.objects.filter(document_id=document_id, id=grant_id).first()
        if grant is None:
            return None
        row = _grant_row(grant)
        grant.delete()
        return row

    def set_archived(self, document_id: UUID, archived_at: datetime | None) -> None:
        Document.objects.filter(id=document_id).update(archived_at=archived_at)

    def purge(self, document_id: UUID) -> list[str]:
        blob_ids = set(
            DocumentVersion.objects.filter(document_id=document_id).values_list(
                "file_blob_id", flat=True
            )
        )
        Document.objects.filter(id=document_id).delete()
        # El trigger ya restó las versiones borradas; cuenta también las de otros departamentos.
        orphans = FileBlob.objects.select_for_update().filter(id__in=blob_ids, version_count=0)
        keys = list(orphans.values_list("storage_key", flat=True))
        orphans.delete()
        FileDeletion.objects.bulk_create(
            [FileDeletion(storage_key=key) for key in keys], ignore_conflicts=True
        )
        return keys

    def pending(self) -> list[str]:
        rows = FileDeletion.objects.order_by("created_at")
        return list(rows.values_list("storage_key", flat=True))

    def claim(self, key: str) -> bool:
        deleted, _ = FileDeletion.objects.filter(storage_key=key).delete()
        return deleted > 0


def _grant_row(grant: DocumentGrant) -> GrantRow:
    return GrantRow(
        id=grant.id,
        user_id=grant.user_id,
        department_id=grant.department_id,
        granted_by=grant.granted_by_id,
        expires_at=grant.expires_at,
        created_at=grant.created_at,
    )
