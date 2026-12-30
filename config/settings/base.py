"""Configuración común a todos los ambientes."""

from pathlib import Path
from typing import Any

import dj_database_url
import django_stubs_ext
import structlog

from config.settings.env import get_env
from motor_rag.shared.infrastructure.logging import mask_sensitive

django_stubs_ext.monkeypatch()

BASE_DIR = Path(__file__).resolve().parent.parent.parent
ENV = get_env()

SECRET_KEY = ENV.django_secret_key.get_secret_value()
DEBUG = ENV.django_debug
ALLOWED_HOSTS = ENV.django_allowed_hosts
CSRF_TRUSTED_ORIGINS = ENV.django_csrf_trusted_origins
CLIENT_IP_HEADER = ENV.client_ip_header

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "django_cotton",
    "motor_rag.shared",
    "motor_rag.audit",
    "motor_rag.ai",
    "motor_rag.identity",
    "motor_rag.access",
    "motor_rag.library",
    "motor_rag.ingestion",
    "motor_rag.retrieval",
    "motor_rag.chat",
    "motor_rag.evaluation",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "motor_rag.shared.interface.middleware.RequestIdMiddleware",
    "motor_rag.shared.interface.middleware.SecurityHeadersMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "motor_rag.demo.interface.middleware.DemoMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
ASGI_APPLICATION = "config.asgi.application"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "ui" / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "motor_rag.shared.interface.context_processors.product",
                "motor_rag.insights.interface.navigation.navigation",
                "motor_rag.demo.interface.context.demo",
            ],
        },
    },
]

DATABASES = {"default": dj_database_url.parse(ENV.database_url, conn_max_age=60)}

# Memoria de búsquedas (ADR 0019): en el proceso, nunca en disco. Unos 4 KB por pregunta:
# 2,000 entradas ocupan cerca de 8 MB, que caben en los 512 MB de Render.
CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    "query_vectors": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "query-vectors",
        "TIMEOUT": 24 * 60 * 60,
        "OPTIONS": {"MAX_ENTRIES": 2000},
    },
}
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True
# Si la base no contesta, falla en segundos en vez de dejar la página esperando (ADR 0037).
DATABASES["default"].setdefault("OPTIONS", {}).update(
    connect_timeout=5,
    keepalives_idle=30,
    keepalives_interval=5,
    keepalives_count=3,
    tcp_user_timeout=10_000,  # milisegundos sin que la red confirme lo enviado
)
DATABASES["default"]["ATOMIC_REQUESTS"] = False
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

MIGRATION_MODULES = {
    "audit": "motor_rag.audit.infrastructure.migrations",
    "ai": "motor_rag.ai.infrastructure.migrations",
    "identity": "motor_rag.identity.infrastructure.migrations",
    "access": "motor_rag.access.infrastructure.migrations",
    "library": "motor_rag.library.infrastructure.migrations",
    "ingestion": "motor_rag.ingestion.infrastructure.migrations",
    "retrieval": "motor_rag.retrieval.infrastructure.migrations",
    "chat": "motor_rag.chat.infrastructure.migrations",
}

AUTH_USER_MODEL = "identity.User"

VERSION = ENV.docta_version
# Nombre que ven los empleados. Provisional: se decide después (PRODUCT.md).
PRODUCT_DISPLAY_NAME = "Docta"
AUTHENTICATION_BACKENDS = ["motor_rag.identity.infrastructure.backends.EmailBackend"]
# Los avisos usan los tonos del sistema de diseño.
MESSAGE_TAGS = {10: "info", 20: "info", 25: "ok", 30: "warn", 40: "err"}

LOGIN_URL = "identity:login"
LOGIN_REDIRECT_URL = "identity:security"
# El enlace para recuperar la contraseña vale una hora.
PASSWORD_RESET_TIMEOUT = 60 * 60
# Sesiones ligadas a la persona para listarlas y cerrarlas a distancia (ADR 0006).
SESSION_ENGINE = "motor_rag.identity.infrastructure.sessions"
SESSION_COOKIE_AGE = 60 * 60 * 24 * 14
# La unicidad del correo la garantiza un índice sobre lower(email), que esta revisión de
# Django no reconoce. El backend busca siempre el correo normalizado.
SILENCED_SYSTEM_CHECKS = ["auth.W004"]
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "es-mx"
TIME_ZONE = "America/Mexico_City"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "ui" / "static"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# Biblioteca (ADR 0014). La ruta relativa se toma desde la raíz del proyecto.
LIBRARY_STORAGE_DIR = BASE_DIR / ENV.library_storage_dir
LIBRARY_STORAGE = ENV.library_storage
CLOUDINARY_CLOUD_NAME = ENV.cloudinary_cloud_name
CLOUDINARY_API_KEY = ENV.cloudinary_api_key
CLOUDINARY_API_SECRET = ENV.cloudinary_api_secret
CLOUDINARY_FOLDER = ENV.cloudinary_folder
# Cloudinary gratuito no recibe archivos de más de 10 MB.
LIBRARY_MAX_UPLOAD_MB = (
    min(ENV.library_max_upload_mb, 10)
    if LIBRARY_STORAGE == "cloudinary"
    else ENV.library_max_upload_mb
)
LIBRARY_MAX_UPLOAD_BYTES = LIBRARY_MAX_UPLOAD_MB * 1024 * 1024
LIBRARY_DAILY_UPLOAD_BYTES = ENV.library_daily_upload_mb * 1024 * 1024
LIBRARY_DAILY_UPLOAD_FILES = ENV.library_daily_upload_files
CLAMAV_ADDRESS = ENV.clamav_address
BACKUP_STATUS_FILE = BASE_DIR / ENV.backup_status_file if ENV.backup_status_file else None
# Archivos grandes van a disco temporal, no a memoria. El primero corta lo que excede el límite.
FILE_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024
# Topes de una petición completa (config/asgi.py): el grande, solo al subir y con sesión.
MAX_REQUEST_BYTES = 1024 * 1024
MAX_UPLOAD_REQUEST_BYTES = LIBRARY_DAILY_UPLOAD_BYTES + MAX_REQUEST_BYTES
FILE_UPLOAD_HANDLERS = [
    "motor_rag.library.interface.uploads.SizeLimitUploadHandler",
    "django.core.files.uploadhandler.MemoryFileUploadHandler",
    "django.core.files.uploadhandler.TemporaryFileUploadHandler",
]

# Correo: en desarrollo llega a Mailpit (http://localhost:8025) por SMTP; en línea sale por la
# API de Brevo (ADR 0041). Sin ninguno de los dos no se envía nada, solo se registra.
BREVO_API_KEY = ENV.brevo_api_key
BREVO_FROM_EMAIL = ENV.brevo_from_email
BREVO_FROM_NAME = ENV.brevo_from_name
BREVO_API_URL = ""  # vacía: la de Brevo. Solo las pruebas la cambian.
if ENV.email_host:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = ENV.email_host
    EMAIL_PORT = ENV.email_port
    EMAIL_HOST_USER = ENV.email_host_user
    EMAIL_HOST_PASSWORD = ENV.email_host_password.get_secret_value()
    EMAIL_USE_TLS = ENV.email_use_tls
    EMAIL_TIMEOUT = 10
elif ENV.brevo_api_key:
    EMAIL_BACKEND = "motor_rag.shared.infrastructure.brevo.BrevoEmailBackend"
else:
    EMAIL_BACKEND = "motor_rag.shared.infrastructure.mail.DiscardEmailBackend"
DEFAULT_FROM_EMAIL = ENV.default_from_email
SITE_URL = ENV.site_url

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"

REST_FRAMEWORK = {
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "EXCEPTION_HANDLER": "motor_rag.shared.interface.problems.problem_exception_handler",
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.CursorPagination",
    "PAGE_SIZE": 50,
}
SPECTACULAR_SETTINGS = {
    "TITLE": "Motor RAG Empresarial",
    "DESCRIPTION": "API para integraciones. La interfaz web no depende de ella.",
    "VERSION": "0.1.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SERVE_PERMISSIONS": ["rest_framework.permissions.IsAuthenticated"],
}

# Channels espera avisos en turnos de 5 s: el límite de lectura debe ser mayor. Con el de
# redis-py 8, que también es de 5 s, se cortaba toda conexión en vivo (ADR 0037).
REDIS_TIMEOUTS = {"socket_connect_timeout": 3, "socket_timeout": 15}
IN_MEMORY_LAYER = {"BACKEND": "channels.layers.InMemoryChannelLayer"}
CHANNEL_LAYERS: dict[str, dict[str, Any]] = {
    "default": IN_MEMORY_LAYER,
    # Para conexiones que no reciben avisos de otros procesos: no dependen de Valkey.
    "local": IN_MEMORY_LAYER,
}
if ENV.redis_url:
    CHANNEL_LAYERS["default"] = {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {"hosts": [{"address": ENV.redis_url, **REDIS_TIMEOUTS}]},
    }

CELERY_BROKER_URL = ENV.redis_url or "memory://"
CELERY_BROKER_TRANSPORT_OPTIONS = REDIS_TIMEOUTS if ENV.redis_url else {}
CELERY_RESULT_BACKEND = None
CELERY_TASK_DEFAULT_QUEUE = "default"
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_TIME_LIMIT = 15 * 60
CELERY_TASK_SOFT_TIME_LIMIT = 14 * 60
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_ROUTES = {"ingestion.*": {"queue": "ingestion"}}
CELERY_BEAT_SCHEDULE = {
    "ingestion-recover": {"task": "ingestion.recover", "schedule": 5 * 60},
    # Cambio de modelo de vectores (ADR 0032): sin nada que rellenar, es una consulta.
    "ingestion-refill-vectors": {"task": "ingestion.refill_vectors", "schedule": 10 * 60},
    # Archivos de documentos eliminados que el almacén no pudo borrar (ADR 0040).
    "library-delete-files": {"task": "library.delete_files", "schedule": 60 * 60},
    # Retención de conversaciones (ADR 0030). Borrar es idempotente: basta varias veces al día.
    "chat-purge-expired": {"task": "chat.purge_expired", "schedule": 6 * 60 * 60},
}

# Solo en el contenedor único (ADR 0039): el worker también lanza lo periódico.
BEAT_IN_WORKER = ENV.beat_in_worker

# "celery" manda los trabajos al worker; "inline" los corre en el momento (solo pruebas).
INGESTION_DISPATCHER = "celery"
AI_PROVIDER = ENV.ai_provider
# Respuesta escrita (ADR 0023): neuronas al día entre todos y respuestas por persona.
AI_CHAT_DAILY_NEURONS = ENV.ai_chat_daily_neurons
AI_CHAT_DAILY_ANSWERS = ENV.ai_chat_daily_answers
CHAT_RETENTION_DAYS = ENV.chat_retention_days
EXTRACTOR_URL = ENV.extractor_url
CLOUDFLARE_ACCOUNT_ID = ENV.cloudflare_account_id
CLOUDFLARE_API_TOKEN = ENV.cloudflare_api_token
# `cargar_corpus` crea personas y documentos ficticios: solo en desarrollo y pruebas.
EVALUATION_CORPUS_ALLOWED = False
# Demo abierta (ADR 0042): entrar sin cuenta, con un rol que solo lee.
DEMO_ENABLED = ENV.demo_enabled
DEMO_DAILY_VISITS = ENV.demo_daily_visits
DEMO_QUESTIONS = ENV.demo_questions
# Tokenizador de bge-m3, descargado con scripts/fetch_tokenizer.py (fuera de Git).
TOKENIZER_PATH = BASE_DIR / "var" / "models" / "bge-m3" / "tokenizer.json"

SHARED_PROCESSORS: list[structlog.typing.Processor] = [
    structlog.contextvars.merge_contextvars,
    structlog.stdlib.add_logger_name,
    structlog.stdlib.add_log_level,
    structlog.processors.TimeStamper(fmt="iso", utc=True),
    mask_sensitive,
]
structlog.configure(
    processors=[
        *SHARED_PROCESSORS,
        structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
    ],
    logger_factory=structlog.stdlib.LoggerFactory(),
    wrapper_class=structlog.stdlib.BoundLogger,
    cache_logger_on_first_use=True,
)
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "structured": {
            "()": structlog.stdlib.ProcessorFormatter,
            "foreign_pre_chain": SHARED_PROCESSORS,
            "processors": [
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.processors.format_exc_info,
                # Otra vez: el texto de un error de la base puede traer un correo.
                mask_sensitive,
                structlog.processors.JSONRenderer()
                if ENV.log_json
                else structlog.dev.ConsoleRenderer(colors=False),
            ],
        },
    },
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "structured"}},
    "root": {"handlers": ["console"], "level": ENV.log_level},
    "loggers": {
        "django.db.backends": {"level": "WARNING"},
        "uvicorn.access": {"level": "WARNING"},
    },
}
