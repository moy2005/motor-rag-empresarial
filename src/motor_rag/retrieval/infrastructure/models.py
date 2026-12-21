from django.conf import settings
from django.db import models

from motor_rag.shared.domain.ids import uuid7


class SearchFeedback(models.Model):
    """«¿Te sirvió?» en la búsqueda (ADR 0025): ejemplo para reentrenar la abstención.

    Guarda las señales, que son números; nunca la pregunta ni los pasajes. Cada quien ve solo
    los suyos: RLS, migración 0002.
    """

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    helpful = models.BooleanField()
    # «proveedor/nombre» de los vectores: con otro modelo, las señales no son comparables.
    embedding_model = models.CharField(max_length=160)
    signals = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "search_feedback"

    def __str__(self) -> str:
        return f"{self.id} {'sí' if self.helpful else 'no'}"


class AbstentionTraining(models.Model):
    """Un reentrenamiento de la neurona con los votos (ADR 0031). Solo números: cuántos
    ejemplos hubo y cómo les fue a la neurona nueva y a la que estaba. La activa es la última
    con resultado «activated»; si no hay, la del archivo del repositorio."""

    class Outcome(models.TextChoices):
        RUNNING = "running"
        ACTIVATED = "activated"  # mejoró: es la que usa la búsqueda
        KEPT = "kept"  # no mejoró: se quedó la anterior
        NOT_ENOUGH = "not_enough"  # faltan votos útiles
        FAILED = "failed"

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+"
    )
    embedding_model = models.CharField(max_length=160)  # «proveedor/nombre»
    outcome = models.CharField(max_length=20, choices=Outcome.choices, default=Outcome.RUNNING)
    baseline_examples = models.PositiveIntegerField(default=0)
    vote_examples = models.PositiveIntegerField(default=0)
    # Lo que logró la nueva con ejemplos que no vio, y la anterior con los mismos.
    validation = models.JSONField(null=True)
    current_auc = models.FloatField(null=True)
    weights = models.JSONField(null=True)  # `AbstentionModel.to_dict()`
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True)

    class Meta:
        db_table = "abstention_training"
        indexes = (
            models.Index(fields=["outcome", "-created_at"], name="abstention_outcome_recent"),
        )
        constraints = (
            models.CheckConstraint(
                condition=~models.Q(outcome="activated") | models.Q(weights__isnull=False),
                name="abstention_activated_has_weights",
            ),
        )

    def __str__(self) -> str:
        return f"{self.created_at:%Y-%m-%d} {self.outcome}"
