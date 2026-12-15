from uuid import uuid4

import pytest

from motor_rag.audit.domain.events import AuditEntry, InvalidAuditEntryError


def test_valid_entry_keeps_its_data() -> None:
    actor = uuid4()
    entry = AuditEntry(
        "identity.login_succeeded",
        actor_id=actor,
        object_type="user",
        object_id=str(actor),
        metadata={"method": "password", "attempts": 1},
        ip="203.0.113.7",
    )
    assert entry.actor_id == actor
    assert entry.metadata["attempts"] == 1


@pytest.mark.parametrize(
    "action",
    [
        "login",
        "Identity.login",
        "identity.",
        "identity login",
        "identity.login-ok",
        "a." + "b" * 80,
    ],
)
def test_action_must_be_module_dot_verb(action: str) -> None:
    with pytest.raises(InvalidAuditEntryError):
        AuditEntry(action)


@pytest.mark.parametrize("key", ["password", "new_password", "reset_token", "otp", "content"])
def test_metadata_rejects_secrets_and_content(key: str) -> None:
    with pytest.raises(InvalidAuditEntryError):
        AuditEntry("identity.password_changed", metadata={key: "x"})


def test_metadata_rejects_nested_values() -> None:
    with pytest.raises(InvalidAuditEntryError):
        AuditEntry("access.member_added", metadata={"roles": ["editor"]})  # type: ignore[dict-item]


def test_object_type_and_id_go_together() -> None:
    with pytest.raises(InvalidAuditEntryError):
        AuditEntry("access.department_created", object_type="department")


def test_entry_cannot_be_changed_after_creation() -> None:
    entry = AuditEntry("identity.logout", metadata={"reason": "manual"})
    with pytest.raises(TypeError):
        entry.metadata["reason"] = "otro"  # type: ignore[index]
