"""Variables de entorno, validadas al arrancar.

Un valor faltante o inválido detiene el arranque con un mensaje claro, en vez de fallar
más tarde durante una petición.
"""

from functools import lru_cache
from typing import Annotated, Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Env(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )

    django_secret_key: SecretStr = Field(min_length=1)
    django_debug: bool = False
    django_allowed_hosts: Annotated[list[str], NoDecode] = Field(default_factory=list)
    django_csrf_trusted_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)
    # Detrás de un proxy: el encabezado donde él escribe la IP de la persona (ADR 0035).
    # Vacío: la de la conexión.
    client_ip_header: str = Field(default="", pattern=r"^[A-Za-z0-9-]*$")
    database_url: str
    redis_url: str | None = None
    # Lo pone infra/unico/arrancar.sh (ADR 0039).
    beat_in_worker: bool = False
    # El commit de la imagen, que pone el Dockerfile (ADR 0043).
    docta_version: str = Field(default="", pattern=r"^[0-9a-f]{0,40}$")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_json: bool = True
    cloudflare_account_id: str = ""
    cloudflare_api_token: SecretStr = SecretStr("")
    # «fake»: vectores simulados, sin red ni cuota. Las pruebas siempre lo usan.
    ai_provider: Literal["cloudflare", "fake"] = "cloudflare"
    # De las 10,000 neuronas gratuitas, 2,000 quedan para buscar y procesar documentos.
    ai_chat_daily_neurons: int = Field(default=8000, ge=0)
    ai_chat_daily_answers: int = Field(default=40, ge=0)
    # Demo abierta (ADR 0042). Nunca con documentos reales: cualquiera entra sin cuenta.
    demo_enabled: bool = False
    demo_daily_visits: int = Field(default=200, ge=1)
    demo_questions: int = Field(default=30, ge=1)
    # Días que se guardan las conversaciones que no citan ningún documento (ADR 0030).
    # Sin valor: no vencen. Las que citan documentos siguen las reglas de su departamento.
    chat_retention_days: int | None = Field(default=None, ge=1)
    # Extractor aislado (ADR 0017). Vacío: se extrae en el worker, sin LibreOffice ni OCR.
    extractor_url: str = ""
    # Correo saliente. Sin host, el correo no sale (ver config/settings/base.py).
    email_host: str = ""
    email_port: int = 1025
    email_host_user: str = ""
    email_host_password: SecretStr = SecretStr("")
    email_use_tls: bool = False
    # Brevo por HTTPS (ADR 0041): se usa si no hay EMAIL_HOST. Render gratis bloquea SMTP.
    brevo_api_key: SecretStr = SecretStr("")
    brevo_from_email: str = Field(default="", pattern=r"^$|^[^@\s<>]+@[^@\s<>]+$")
    brevo_from_name: str = Field(default="", max_length=70)
    default_from_email: str = "Docta <no-responder@docta.local>"
    # Dirección pública, para enlaces en correos enviados desde la terminal o tareas.
    site_url: str = "http://localhost:8000"
    # Biblioteca: carpeta de los archivos en disco y tamaño máximo de cada uno.
    library_storage_dir: str = "media/biblioteca"
    # «cloudinary» en línea, donde el disco se borra (ADR 0040): la carpeta queda como copia.
    library_storage: Literal["disk", "cloudinary"] = "disk"
    cloudinary_cloud_name: str = Field(default="", pattern=r"^[A-Za-z0-9_-]*$")
    cloudinary_api_key: str = Field(default="", pattern=r"^[0-9]*$")
    cloudinary_api_secret: SecretStr = SecretStr("")
    # Carpeta dentro de Cloudinary: cada ambiente debe usar la suya.
    cloudinary_folder: str = Field(default="docta", pattern=r"^[a-z0-9-]{1,40}$")
    library_max_upload_mb: int = Field(default=50, ge=1, le=200)
    # Cuánto puede subir cada persona en 24 horas (fase 9).
    library_daily_upload_mb: int = Field(default=300, ge=1, le=10_000)
    library_daily_upload_files: int = Field(default=100, ge=1, le=10_000)
    # Antivirus (ADR 0034): «servidor:puerto» de clamd. Vacío: no se revisa. Con valor, si no
    # responde, no se guarda ningún archivo.
    clamav_address: str = Field(default="", pattern=r"^$|^[A-Za-z0-9.-]+:[0-9]{1,5}$")
    # Resultado del servicio de respaldos (ADR 0038). Vacío: Operación no habla de respaldos.
    backup_status_file: str = ""

    @field_validator("django_allowed_hosts", "django_csrf_trusted_origins", mode="before")
    @classmethod
    def split_commas(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @model_validator(mode="after")
    def brevo_is_complete(self) -> Self:
        key = self.brevo_api_key.get_secret_value()
        if self.email_host or not key:
            return self
        if not self.brevo_from_email:
            raise ValueError("BREVO_API_KEY necesita BREVO_FROM_EMAIL, verificado en Brevo")
        if key.startswith("xsmtpsib-"):
            raise ValueError("BREVO_API_KEY es la clave de SMTP: la de la API empieza con xkeysib-")
        return self

    @model_validator(mode="after")
    def cloudinary_is_complete(self) -> Self:
        parts = (self.cloudinary_cloud_name, self.cloudinary_api_key, self.cloudinary_api_secret)
        if self.library_storage == "cloudinary" and not all(parts):
            raise ValueError(
                "LIBRARY_STORAGE=cloudinary necesita CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY "
                "y CLOUDINARY_API_SECRET"
            )
        return self


@lru_cache
def get_env() -> Env:
    return Env()  # type: ignore[call-arg]
