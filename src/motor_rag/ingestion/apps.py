from django.apps import AppConfig


class IngestionConfig(AppConfig):
    name = "motor_rag.ingestion"
    label = "ingestion"
    verbose_name = "Ingesta"

    def ready(self) -> None:
        from motor_rag.ingestion.interface import receivers  # noqa: F401
