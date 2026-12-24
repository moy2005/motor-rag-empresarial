import io
import logging
import sys
from typing import Any

from celery import current_app
from celery.app.log import Logging
from django.conf import settings

from motor_rag.shared.infrastructure.logging import HIDDEN, mask_sensitive


def test_masks_sensitive_keys() -> None:
    event = {"event": "login", "password": "secreto", "api_token": "abc", "question": "¿x?"}
    result = mask_sensitive(None, "info", event)
    assert result["password"] == HIDDEN
    assert result["api_token"] == HIDDEN
    assert result["question"] == HIDDEN
    assert result["event"] == "login"


def test_masks_emails_inside_text() -> None:
    result = mask_sensitive(None, "info", {"event": "falló el acceso de ana.lopez@empresa.mx"})
    assert result["event"] == "falló el acceso de [correo]"


def test_masks_nested_values() -> None:
    result = mask_sensitive(None, "info", {"event": "x", "extra": {"Authorization": "Bearer t"}})
    assert result["extra"] == {"Authorization": HIDDEN}


def test_errors_do_not_leak_emails() -> None:
    """El detalle de un error de la base trae el valor repetido, por ejemplo un correo."""
    handler = logging.StreamHandler(io.StringIO())
    logging_config: Any = settings.LOGGING
    formatter = dict(logging_config["formatters"]["structured"])
    handler.setFormatter(formatter.pop("()")(**formatter))
    try:
        raise ValueError("DETAIL: Key (email)=(ana.lopez@empresa.mx) already exists.")
    except ValueError:
        record = logging.LogRecord("x", logging.ERROR, "x", 1, "falló", None, sys.exc_info())
    line = handler.format(record)
    assert "Key (email)" in line
    assert "ana.lopez" not in line


def test_the_worker_keeps_the_masking() -> None:
    """Celery cambia los registros por los suyos, que no ocultan nada, si nadie se lo impide."""
    before = list(logging.getLogger().handlers)
    receivers = Logging(current_app).setup_logging_subsystem(loglevel="INFO")
    assert receivers
    assert logging.getLogger().handlers == before
