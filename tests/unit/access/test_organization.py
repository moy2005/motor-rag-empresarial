import pytest

from motor_rag.access.domain.organization import (
    RETENTION_CHOICES,
    DepartmentRules,
    InvalidDepartmentNameError,
    InvalidRetentionError,
    clean_name,
    slugify,
)


@pytest.mark.parametrize(
    ("name", "slug"),
    [
        ("Recursos Humanos", "recursos-humanos"),
        ("  Jurídico   y Compras ", "juridico-y-compras"),
        ("TI / Soporte", "ti-soporte"),
        ("Año 2027", "ano-2027"),
    ],
)
def test_slug(name: str, slug: str) -> None:
    assert slugify(clean_name(name)) == slug


@pytest.mark.parametrize("name", ["", " ", "A", "x" * 81])
def test_name_length(name: str) -> None:
    with pytest.raises(InvalidDepartmentNameError):
        clean_name(name)


def test_name_spaces_are_collapsed() -> None:
    assert clean_name("  Legal   Corporativo ") == "Legal Corporativo"


def test_department_rules_take_only_listed_periods() -> None:
    for days in RETENTION_CHOICES:
        assert DepartmentRules(days).retention_days == days
    assert DepartmentRules() == DepartmentRules(None, writing_allowed=True)
    with pytest.raises(InvalidRetentionError):
        DepartmentRules(45)
