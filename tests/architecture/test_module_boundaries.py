"""Un módulo solo puede usar a otro a través de su `api.py`.

Complementa los contratos de import-linter en `pyproject.toml`, que no expresan esta regla.
"""

import grimp
import pytest

pytestmark = pytest.mark.architecture
ROOT = "motor_rag"
COMMON = "shared"


def _module_of(name: str) -> str | None:
    parts = name.split(".")
    return parts[1] if len(parts) > 1 else None


def _is_public(name: str, module: str) -> bool:
    public = f"{ROOT}.{module}.api"
    return name in (public, f"{ROOT}.{module}") or name.startswith(f"{public}.")


def test_modules_only_use_each_other_through_api() -> None:
    graph = grimp.build_graph(ROOT)
    violations = []
    for importer in sorted(graph.modules):
        source = _module_of(importer)
        for imported in sorted(graph.find_modules_directly_imported_by(importer)):
            target = _module_of(imported)
            if target is None or target in (source, COMMON):
                continue
            if not _is_public(imported, target):
                violations.append(f"{importer} -> {imported}")
    assert not violations, "Importaciones que saltan el api.py:\n" + "\n".join(violations)
