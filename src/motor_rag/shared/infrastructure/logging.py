"""Enmascarado de datos sensibles en los logs."""

import re
from collections.abc import MutableMapping
from typing import Any

SENSITIVE_KEY_PARTS = (
    "password",
    "token",
    "secret",
    "authorization",
    "cookie",
    "api_key",
    "content",
    "question",
)
EMAIL_PATTERN = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
HIDDEN = "[oculto]"


def _mask(key: str, value: Any) -> Any:
    if any(part in key.lower() for part in SENSITIVE_KEY_PARTS):
        return HIDDEN
    if isinstance(value, str):
        return EMAIL_PATTERN.sub("[correo]", value)
    if isinstance(value, dict):
        return {str(k): _mask(str(k), v) for k, v in value.items()}
    return value


def mask_sensitive(
    _logger: Any, _method: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    for key, value in list(event_dict.items()):
        event_dict[key] = _mask(key, value)
    return event_dict
