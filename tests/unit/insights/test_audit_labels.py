import pytest

from motor_rag.insights.domain.audit_labels import LABELS, detail_value, label_for, safe_cell


@pytest.mark.parametrize("value", ["=1+1", "+1", "-1", "@SUM(A1)", "\tx", "\rx"])
def test_formulas_are_neutralized(value: str) -> None:
    assert safe_cell(value) == f"'{value}"


@pytest.mark.parametrize("value", ["Ana Ruiz", "10.0.0.1", "", None, 3])
def test_plain_values_stay_the_same(value: object) -> None:
    assert safe_cell(value) == ("" if value is None else str(value))


def test_unknown_actions_show_their_code() -> None:
    assert label_for("library.document_uploaded") == "library.document_uploaded"


def test_every_label_is_a_valid_action_code() -> None:
    from motor_rag.audit.domain.events import ACTION_PATTERN

    assert all(ACTION_PATTERN.match(code) for code in LABELS)


def test_role_values_are_translated() -> None:
    assert detail_value("manager") == "Responsable"
    assert detail_value(True) == "Sí"
