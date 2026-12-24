import os

from celery import Celery
from celery.beat import EmbeddedService
from celery.signals import setup_logging, worker_ready
from django.conf import settings

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.local")

BEAT_SCHEDULE = "/tmp/tareas"  # noqa: S108 (se puede perder: al encender corre todo)

app = Celery("motor_rag")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
# Los paneles no son una app de Django: no tienen modelos.
app.autodiscover_tasks(["motor_rag.insights"])


@setup_logging.connect
def keep_django_logging(**_: object) -> None:
    """Que alguien atienda esta señal basta para que Celery no cambie los registros por los suyos,
    que no ocultan correos ni secretos."""


@worker_ready.connect
def start_beat(**_: object) -> None:
    """En el contenedor único (ADR 0039), lo periódico corre en un hilo del worker: `--beat`
    abriría otro proceso de 100 MB. Al encender corre todo una vez, porque ese alojamiento se
    duerme sin visitas y olvida cuándo tocaba: lo de cada 6 horas nunca llegaría."""
    if not settings.BEAT_IN_WORKER:
        return
    for entry in app.conf.beat_schedule.values():
        app.send_task(entry["task"])
    EmbeddedService(app, thread=True, schedule_filename=BEAT_SCHEDULE).start()  # type: ignore[union-attr]
