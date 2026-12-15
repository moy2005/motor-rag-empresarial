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
