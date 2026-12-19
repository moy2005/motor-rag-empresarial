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
