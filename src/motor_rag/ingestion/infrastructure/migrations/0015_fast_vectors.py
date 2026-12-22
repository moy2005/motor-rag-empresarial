"""La regla de los vectores se revisa solo en los que encuentra la búsqueda (ADR 0036).

Es la misma regla. Sin `OFFSET 0`, PostgreSQL la convierte en una lista con todos los fragmentos
que la persona puede leer y la arma en cada búsqueda: con 50,000 tardaba unos 180 ms.
"""

from django.db import migrations

SQL = """
ALTER POLICY chunk_embedding_select ON chunk_embedding USING (
  EXISTS (SELECT 1 FROM chunk c WHERE c.id = chunk_embedding.chunk_id OFFSET 0)
);
"""

REVERSE = """
ALTER POLICY chunk_embedding_select ON chunk_embedding USING (
  EXISTS (SELECT 1 FROM chunk c WHERE c.id = chunk_embedding.chunk_id)
);
"""


class Migration(migrations.Migration):
    dependencies = [("ingestion", "0014_embedding_candidate")]

    operations = [migrations.RunSQL(SQL, REVERSE)]
