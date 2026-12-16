"""El corpus de evaluación cargado una vez por archivo de pruebas, no una vez por prueba.

Se carga dentro de una transacción que se deshace al terminar el archivo. Cada prueba corre
en un punto de guardado dentro de ella, así que lo que cambie tampoco pasa a la siguiente.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from django.db import connection, transaction
from django.test import override_settings

from motor_rag.evaluation.application.load import LoadReport, load_corpus
from motor_rag.evaluation.infrastructure.files import Corpus, read_corpus
from motor_rag.evaluation.infrastructure.render import render
from motor_rag.evaluation.infrastructure.target import ModulesTarget

EVALS = Path(__file__).resolve().parents[2] / "evals"


@pytest.fixture(scope="module")
def loaded_corpus(
    django_db_setup: None,
    django_db_blocker: pytest.FixtureRequest,
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[tuple[Corpus, LoadReport]]:
    storage = tmp_path_factory.mktemp("archivos")
    with (
        django_db_blocker.unblock(),  # type: ignore[attr-defined]
        override_settings(LIBRARY_STORAGE_DIR=storage),
        transaction.atomic(),
    ):
        corpus = read_corpus(EVALS)
        report = load_corpus(
            corpus.organization, corpus.documents, target=ModulesTarget(), render=render
        )
        # Pruebas anteriores vacían las tablas y PostgreSQL las da por vacías; con esa idea
        # elige planes que tardan segundos. ANALYZE ve lo que esta transacción insertó, y
        # sus estadísticas se deshacen con ella.
        with connection.cursor() as cursor:
            cursor.execute("ANALYZE")
        yield corpus, report
        transaction.set_rollback(True)
