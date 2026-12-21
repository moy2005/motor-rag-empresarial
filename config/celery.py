import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.local")

app = Celery("motor_rag")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
# Los paneles no son una app de Django: no tienen modelos.
app.autodiscover_tasks(["motor_rag.insights"])
