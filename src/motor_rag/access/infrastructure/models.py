from django.conf import settings
from django.db import models
from django.db.models.functions import Lower

from motor_rag.access.domain.organization import RETENTION_CHOICES
from motor_rag.access.domain.roles import DepartmentRole
from motor_rag.shared.domain.ids import uuid7


class Department(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    name = models.CharField("nombre", max_length=80)
    slug = models.SlugField("identificador", max_length=80)
    created_at = models.DateTimeField("alta", auto_now_add=True)
    archived_at = models.DateTimeField("archivado", null=True, blank=True)
    # Reglas del departamento (ADR 0030). Sin plazo: sus conversaciones no vencen por él.
    retention_days = models.PositiveIntegerField("días que se guardan", null=True, blank=True)
    writing_allowed = models.BooleanField("su texto puede ir al modelo que escribe", default=True)

    class Meta:
        db_table = "department"
        verbose_name = "departamento"
        constraints = (
            models.UniqueConstraint(Lower("name"), name="department_name_unique"),
            models.UniqueConstraint("slug", name="department_slug_unique"),
            models.CheckConstraint(
                condition=models.Q(slug__regex=r"^[a-z0-9]+(-[a-z0-9]+)*$"),
                name="department_slug_format",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    retention_days__in=[d for d in RETENTION_CHOICES if d is not None]
                )
                | models.Q(retention_days__isnull=True),
                name="department_retention_choices",
            ),
        )

    def __str__(self) -> str:
        return self.name


class Membership(models.Model):
    class Role(models.TextChoices):
        READER = DepartmentRole.READER, "Lector"
        EDITOR = DepartmentRole.EDITOR, "Editor"
        MANAGER = DepartmentRole.MANAGER, "Responsable"

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships"
    )
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="memberships")
    role = models.CharField("rol", max_length=20, choices=Role.choices)
    created_at = models.DateTimeField("alta", auto_now_add=True)

    class Meta:
        db_table = "membership"
        verbose_name = "membresía"
        constraints = (
            models.UniqueConstraint("user", "department", name="membership_user_department"),
            models.CheckConstraint(
                condition=models.Q(role__in=[role.value for role in DepartmentRole]),
                name="membership_role_valid",
            ),
        )
        indexes = (models.Index(fields=["department", "role"], name="membership_department_role"),)

    def __str__(self) -> str:
        return f"{self.user_id} · {self.department_id} · {self.role}"
