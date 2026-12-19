from typing import ClassVar

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from motor_rag.chat.domain.conversation import Mode, Role, Status
from motor_rag.chat.domain.feedback import MAX_COMMENT, Reason
from motor_rag.shared.domain.ids import uuid7


class Conversation(models.Model):
    """Solo la ve quien la empezó: RLS, migración 0002."""

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    title = models.CharField("título", max_length=80)
    created_at = models.DateTimeField(auto_now_add=True)
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "conversation"
        indexes: ClassVar[list[models.Index]] = [
            models.Index(fields=["user", "-created_at"], name="conversation_user_recent")
        ]

    def __str__(self) -> str:
        return self.title


class Message(models.Model):
    """Una pregunta o una respuesta, en orden dentro de su conversación."""

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="+")
    sequence = models.PositiveIntegerField()
    role = models.CharField(max_length=20, choices=[(r.value, r.value) for r in Role])
    content = models.TextField(blank=True)
    # Solo respuestas: cómo terminó y de qué modo se armó.
    status = models.CharField(
        max_length=20, choices=[(s.value, s.value) for s in Status], blank=True
    )
    mode = models.CharField(max_length=20, choices=[(m.value, m.value) for m in Mode], blank=True)
    # Solo respuestas: la pregunta que responden. Puede haber una extractiva y varias escritas.
    reply_to = models.ForeignKey("self", on_delete=models.CASCADE, null=True, related_name="+")
    # Solo preguntas de seguimiento: la pregunta completa con la que se buscó.
    search_text = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "message"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint("conversation", "sequence", name="message_sequence_unique"),
            models.CheckConstraint(
                condition=Q(role__in=[r.value for r in Role]), name="message_role_valid"
            ),
            models.CheckConstraint(
                condition=(
                    Q(role=Role.PERSON, status="", mode="", reply_to__isnull=True)
                    | Q(
                        role=Role.ASSISTANT,
                        reply_to__isnull=False,
                        search_text="",
                        status__in=[s.value for s in Status],
                        mode__in=[m.value for m in Mode],
                    )
                ),
                name="message_answer_fields",
            ),
            models.CheckConstraint(
                condition=~Q(role=Role.PERSON, content=""), name="message_question_not_empty"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.conversation_id} #{self.sequence}"


class Citation(models.Model):
    """Una frase de un fragmento que sustenta una respuesta: `chunk.content[start:end]`.

    El fragmento no cambia nunca, así que la posición tampoco se desfasa. Si la versión se
    borra, la base deja `chunk` en NULL (migración 0002) y la respuesta se oculta.
    """

    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="+")
    marker = models.PositiveSmallIntegerField()
    chunk = models.ForeignKey(
        "ingestion.Chunk", on_delete=models.DO_NOTHING, null=True, related_name="+"
    )
    start = models.PositiveIntegerField()
    end = models.PositiveIntegerField()
    # Puntuación con que se eligió la frase: sirve para entrenar la abstención del chat.
    score = models.FloatField()

    class Meta:
        db_table = "citation"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint("message", "marker", name="citation_marker_unique"),
            models.CheckConstraint(condition=Q(marker__gte=1), name="citation_marker_positive"),
            models.CheckConstraint(condition=Q(end__gt=F("start")), name="citation_span_valid"),
        ]

    def __str__(self) -> str:
        return f"{self.message_id} [{self.marker}]"


class GenerationRun(models.Model):
    """Con qué instrucciones y en cuánto tiempo se escribió una respuesta. El modelo y lo que
    gastó están en `ai_call`."""

    message = models.OneToOneField(
        Message, on_delete=models.CASCADE, primary_key=True, related_name="+"
    )
    call = models.OneToOneField("ai.AICall", on_delete=models.PROTECT, related_name="+")
    prompt = models.CharField(max_length=40)
    finish_reason = models.CharField(max_length=20, blank=True)
    first_text_ms = models.PositiveIntegerField(null=True)
    duration_ms = models.PositiveIntegerField()

    class Meta:
        db_table = "generation_run"

    def __str__(self) -> str:
        return f"{self.message_id} {self.prompt}"


class MessageDepartment(models.Model):
    """Departamentos a los que la persona limitó una pregunta (ADR 0025). Sin filas: todos."""

    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="+")
    department = models.ForeignKey("access.Department", on_delete=models.PROTECT, related_name="+")

    class Meta:
        db_table = "message_department"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint("message", "department", name="message_department_unique")
        ]

    def __str__(self) -> str:
        return f"{self.message_id} {self.department_id}"


class RetrievalRun(models.Model):
    """Con qué señales se encontró una respuesta extractiva. Solo números: con el voto de la
    persona, es un ejemplo para reentrenar la abstención (ADR 0025)."""

    message = models.OneToOneField(
        Message, on_delete=models.CASCADE, primary_key=True, related_name="+"
    )
    embedding_model = models.CharField(max_length=160)  # «proveedor/nombre»
    signals = models.JSONField()

    class Meta:
        db_table = "retrieval_run"

    def __str__(self) -> str:
        return str(self.message_id)


class Feedback(models.Model):
    """«¿Te sirvió?» de una respuesta. La persona se deduce de la conversación."""

    message = models.OneToOneField(
        Message, on_delete=models.CASCADE, primary_key=True, related_name="+"
    )
    helpful = models.BooleanField()
    # Solo si no sirvió, y solo si la persona quiere decirlo.
    reason = models.CharField(
        max_length=20, choices=[(r.value, r.value) for r in Reason], blank=True
    )
    comment = models.CharField(max_length=MAX_COMMENT, blank=True)

    class Meta:
        db_table = "feedback"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.CheckConstraint(
                condition=Q(helpful=False) | Q(reason="", comment=""),
                name="feedback_reason_only_if_unhelpful",
            ),
            models.CheckConstraint(
                condition=Q(reason__in=["", *(r.value for r in Reason)]),
                name="feedback_reason_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.message_id} {'sí' if self.helpful else 'no'}"
