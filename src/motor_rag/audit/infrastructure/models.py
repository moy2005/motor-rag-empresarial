from typing import ClassVar

from django.db import models
from django.utils import timezone

from motor_rag.audit.domain.events import (
    MAX_ACTION_LENGTH,
    MAX_OBJECT_ID_LENGTH,
    MAX_OBJECT_TYPE_LENGTH,
)


class AuditEvent(models.Model):
    """Fila de la bitácora. Solo se inserta: un trigger impide editarla o borrarla.

    `actor_id` no es una llave foránea a propósito: el evento debe sobrevivir aunque la
    persona se dé de baja, y `audit` no depende de `identity`.
    """

    id = models.BigAutoField(primary_key=True)
    created_at = models.DateTimeField("fecha", default=timezone.now)
    actor_id = models.UUIDField("persona", null=True, blank=True)
    action = models.CharField("acción", max_length=MAX_ACTION_LENGTH)
    object_type = models.CharField("tipo de objeto", max_length=MAX_OBJECT_TYPE_LENGTH, blank=True)
    object_id = models.CharField("objeto", max_length=MAX_OBJECT_ID_LENGTH, blank=True)
    metadata = models.JSONField("detalle", default=dict, blank=True)
    ip = models.GenericIPAddressField("IP", null=True, blank=True)

    class Meta:
        db_table = "audit_event"
        verbose_name = "evento de auditoría"
        verbose_name_plural = "eventos de auditoría"
        ordering = ("-created_at", "-id")
        indexes: ClassVar[list[models.Index]] = [
            models.Index(fields=["-created_at", "-id"], name="audit_event_recent_idx"),
            models.Index(fields=["actor_id", "-created_at"], name="audit_event_actor_idx"),
            models.Index(fields=["action", "-created_at"], name="audit_event_action_idx"),
            models.Index(fields=["object_type", "object_id"], name="audit_event_object_idx"),
        ]
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.CheckConstraint(
                condition=models.Q(action__regex=r"^[a-z]+(\.[a-z_]+)+$"),
                name="audit_event_action_format",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(object_type="", object_id="")
                    | (~models.Q(object_type="") & ~models.Q(object_id=""))
                ),
                name="audit_event_object_complete",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.action}"
