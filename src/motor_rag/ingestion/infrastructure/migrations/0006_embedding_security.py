"""Vectores: segunda barrera, borrado en cascada, modelo activo e índice HNSW (ADR 0003 y 0015).

- `chunk_embedding` es contenido: se ve si se ve su fragmento. Solo el worker lo escribe.
- `embedding_model` no es contenido: no lleva RLS.
- `chunk.content_hash` debe ser el SHA-256 de `content` (ADR 0016).
- bge-m3 en Cloudflare queda registrado y activo, con un índice HNSW parcial solo para sus
  vectores: los de otro modelo no se mezclan en la búsqueda. Parámetros por defecto
  (m=16, ef_construction=64); la fase 6 los mide.
"""

from django.db import migrations

BGE_M3_ID = "01940000-0000-7000-8000-00000000b6e3"

CASCADE = """
DO $$
DECLARE
  item record;
BEGIN
  FOR item IN
    SELECT c.conname FROM pg_constraint c
    JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY (c.conkey)
    WHERE c.contype = 'f' AND c.conrelid = 'chunk_embedding'::regclass
      AND a.attname = 'chunk_id'
  LOOP
    EXECUTE format('ALTER TABLE chunk_embedding DROP CONSTRAINT %I', item.conname);
  END LOOP;
  ALTER TABLE chunk_embedding ADD CONSTRAINT chunk_embedding_chunk_id_fk FOREIGN KEY (chunk_id)
    REFERENCES chunk (id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED;
END $$;
"""

FORWARD = f"""
ALTER TABLE chunk ADD CONSTRAINT chunk_content_hash_matches
  CHECK (content_hash = encode(sha256(convert_to(content, 'UTF8')), 'hex'));

ALTER TABLE chunk_embedding ENABLE ROW LEVEL SECURITY;
ALTER TABLE chunk_embedding FORCE ROW LEVEL SECURITY;
CREATE POLICY chunk_embedding_select ON chunk_embedding FOR SELECT
  USING (EXISTS (SELECT 1 FROM chunk c WHERE c.id = chunk_id));

GRANT SELECT, INSERT, DELETE ON chunk_embedding TO motor_worker;
GRANT SELECT, INSERT ON embedding_model TO motor_worker;

INSERT INTO embedding_model (id, provider, name, dimensions, is_active, created_at)
VALUES ('{BGE_M3_ID}', 'cloudflare', '@cf/baai/bge-m3', 1024, true, now())
ON CONFLICT (provider, name) DO NOTHING;

CREATE UNIQUE INDEX embedding_model_one_active ON embedding_model (is_active) WHERE is_active;

CREATE INDEX chunk_embedding_bge_m3_hnsw ON chunk_embedding
  USING hnsw (embedding vector_cosine_ops)
  WHERE embedding_model_id = '{BGE_M3_ID}';
"""

REVERSE = """
ALTER TABLE chunk DROP CONSTRAINT chunk_content_hash_matches;
DROP INDEX chunk_embedding_bge_m3_hnsw;
DROP INDEX embedding_model_one_active;
REVOKE ALL ON chunk_embedding, embedding_model FROM motor_worker;
DROP POLICY chunk_embedding_select ON chunk_embedding;
ALTER TABLE chunk_embedding NO FORCE ROW LEVEL SECURITY;
ALTER TABLE chunk_embedding DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [("ingestion", "0005_embeddings")]

    operations = [
        migrations.RunSQL(CASCADE, migrations.RunSQL.noop),
        migrations.RunSQL(FORWARD, REVERSE),
    ]
