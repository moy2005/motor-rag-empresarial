"""Pruebas automáticas. Nunca llaman a servicios externos."""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "solo-para-pruebas-" + "x" * 40)
os.environ.setdefault(
    "DATABASE_URL", "postgres://motor_migrator:motor_migrator_local@localhost:5434/motor_rag"
)
os.environ["REDIS_URL"] = ""
os.environ["CLOUDFLARE_API_TOKEN"] = ""
os.environ["CLOUDINARY_CLOUD_NAME"] = ""
os.environ["CLOUDINARY_API_KEY"] = ""
os.environ["CLOUDINARY_API_SECRET"] = ""
os.environ["BREVO_API_KEY"] = ""
os.environ["BREVO_FROM_EMAIL"] = ""
os.environ["BREVO_FROM_NAME"] = ""
os.environ["LIBRARY_STORAGE"] = "disk"
os.environ["LOG_JSON"] = "true"

from config.settings.base import *  # noqa: F403

ALLOWED_HOSTS = ["testserver", "localhost"]
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
CELERY_TASK_ALWAYS_EAGER = True
INGESTION_DISPATCHER = "inline"
EVALUATION_CORPUS_ALLOWED = True
DEMO_ENABLED = False
AI_PROVIDER = "fake"
EXTRACTOR_URL = ""
CLOUDFLARE_ACCOUNT_ID = ""
