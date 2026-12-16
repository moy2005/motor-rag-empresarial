"""Búsqueda de texto en los fragmentos (ADR 0018).

- `es_motor_rag`: español con raíces, sin acentos. «Política» y «politica» dan lo mismo.
- `content_tsv` es una columna generada: PostgreSQL la recalcula, nunca se desfasa.
- GIN sobre `content_tsv` para la búsqueda léxica y GIN de trigramas sobre `content` para
  códigos exactos como `INC-2041`.
"""

import django.contrib.postgres.indexes
import django.contrib.postgres.search
from django.db import migrations, models

CONFIG = """
CREATE TEXT SEARCH CONFIGURATION es_motor_rag (COPY = spanish);
ALTER TEXT SEARCH CONFIGURATION es_motor_rag
  ALTER MAPPING FOR hword, hword_part, word WITH unaccent, spanish_stem;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("ingestion", "0009_stage_run_security"),
        ("library", "0006_version_status"),
    ]

    operations = [
        migrations.RunSQL(CONFIG, "DROP TEXT SEARCH CONFIGURATION es_motor_rag;"),
        migrations.AddField(
            model_name="chunk",
            name="content_tsv",
            field=models.GeneratedField(
                db_persist=True,
                expression=django.contrib.postgres.search.SearchVector(
                    "content", config="es_motor_rag"
                ),
                output_field=django.contrib.postgres.search.SearchVectorField(),
            ),
        ),
        migrations.AddIndex(
            model_name="chunk",
            index=django.contrib.postgres.indexes.GinIndex(
                fields=["content_tsv"], name="chunk_content_tsv"
            ),
        ),
        migrations.AddIndex(
            model_name="chunk",
            index=django.contrib.postgres.indexes.GinIndex(
                fields=["content"], name="chunk_content_trgm", opclasses=["gin_trgm_ops"]
            ),
        ),
    ]
