from typing import ClassVar

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from motor_rag.access.api import Visibility
from motor_rag.library.domain.documents import VersionStatus
from motor_rag.library.domain.files import FileKind
from motor_rag.shared.domain.ids import uuid7


class FileBlob(models.Model):
    """Un archivo único por contenido. Varios documentos pueden compartirlo sin saberlo."""

    sha256 = models.CharField(max_length=64)
    storage_key = models.CharField(max_length=200)
    size_bytes = models.BigIntegerField()
    mime_type = models.CharField(max_length=120)
    page_count = models.PositiveIntegerField(null=True, blank=True)
    # Cuántas versiones lo usan, de cualquier departamento. Lo mantiene un trigger porque
    # RLS oculta las versiones ajenas y contarlas desde la aplicación daría menos.
    version_count = models.PositiveIntegerField(default=0, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "file_blob"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint("sha256", name="file_blob_sha256_unique"),
            models.CheckConstraint(condition=Q(size_bytes__gt=0), name="file_blob_size_positive"),
            models.CheckConstraint(
                condition=Q(mime_type__in=[kind.mime_type for kind in FileKind]),
                name="file_blob_mime_type_valid",
            ),
            models.CheckConstraint(
                condition=Q(sha256__regex=r"^[0-9a-f]{64}$"), name="file_blob_sha256_format"
            ),
        ]

    def __str__(self) -> str:
        return self.sha256[:12]


class FileDeletion(models.Model):
    """Archivo sin dueño que falta borrar del almacén (ADR 0040). Se anota en la transacción que
    elimina el documento; la clave es un hash, no dice de qué documento era."""

    storage_key = models.CharField(max_length=200, primary_key=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "file_deletion"

    def __str__(self) -> str:
        return self.storage_key


class Document(models.Model):
    class VisibilityChoice(models.TextChoices):
        ORGANIZATION = Visibility.ORGANIZATION, "Toda la organización"
        DEPARTMENT = Visibility.DEPARTMENT, "Solo el departamento"
        RESTRICTED = Visibility.RESTRICTED, "Restringido"

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    title = models.CharField("título", max_length=200)
    department = models.ForeignKey(
        "access.Department", on_delete=models.PROTECT, related_name="documents"
    )
    visibility = models.CharField("visibilidad", max_length=20, choices=VisibilityChoice.choices)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "document"
        verbose_name = "documento"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.CheckConstraint(
                condition=Q(visibility__in=[value.value for value in Visibility]),
                name="document_visibility_valid",
            ),
        ]
        indexes: ClassVar[list[models.Index]] = [
            models.Index(fields=["department", "archived_at"], name="document_department_archived"),
            models.Index(fields=["-created_at", "-id"], name="document_recent"),
        ]

    def __str__(self) -> str:
        return self.title


class DocumentVersion(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="versions")
    file_blob = models.ForeignKey(FileBlob, on_delete=models.PROTECT, related_name="versions")
    version_number = models.PositiveIntegerField()
    original_filename = models.CharField(max_length=255)
    is_active = models.BooleanField(default=False)
    status = models.CharField(
        max_length=12,
        choices=[(s.value, s.value) for s in VersionStatus],
        default=VersionStatus.PROCESSING.value,
    )
    # Mensaje en español para quien sube: por qué falló. Nunca contenido del archivo.
    status_detail = models.CharField(max_length=300, blank=True, default="")
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "document_version"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(
                "document", "version_number", name="document_version_number_unique"
            ),
            models.UniqueConstraint(
                "document", condition=Q(is_active=True), name="document_version_one_active"
            ),
            models.CheckConstraint(
                condition=Q(version_number__gte=1), name="document_version_number_positive"
            ),
            models.CheckConstraint(
                condition=Q(is_active=False) | Q(status=VersionStatus.READY.value),
                name="document_version_active_is_ready",
            ),
        ]

    def __str__(self) -> str:
        return f"v{self.version_number}"


class DocumentGrant(models.Model):
    """Acceso explícito a una persona o a un departamento, con vencimiento opcional."""

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="grants")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="+"
    )
    department = models.ForeignKey(
        "access.Department", null=True, blank=True, on_delete=models.CASCADE, related_name="+"
    )
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "document_grant"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.CheckConstraint(
                condition=(Q(user__isnull=False) & Q(department__isnull=True))
                | (Q(user__isnull=True) & Q(department__isnull=False)),
                name="document_grant_one_recipient",
            ),
            models.UniqueConstraint(
                "document", "user", condition=Q(user__isnull=False), name="document_grant_user"
            ),
            models.UniqueConstraint(
                "document",
                "department",
                condition=Q(department__isnull=False),
                name="document_grant_department",
            ),
        ]

    def __str__(self) -> str:
        return f"acceso a {self.document_id}"


class Tag(models.Model):
    """Etiqueta compartida por toda la organización. Solo un nombre: no es contenido."""

    name = models.CharField(max_length=40)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tag"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(Lower("name"), name="tag_name_unique"),
        ]

    def __str__(self) -> str:
        return self.name


class DocumentTag(models.Model):
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="+")
    tag = models.ForeignKey(Tag, on_delete=models.CASCADE, related_name="+")

    class Meta:
        db_table = "document_tag"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint("document", "tag", name="document_tag_unique"),
        ]

    def __str__(self) -> str:
        return f"{self.document_id}:{self.tag_id}"
