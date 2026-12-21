"""Trabajos abiertos y fallas para el panel de operación, sin ver ningún documento (ADR 0029).

Como las funciones de los paneles de uso y calidad (ADR 0027 y 0028): corren como
`motor_search`, omiten RLS para contar los trabajos de todos y solo responden si la persona de
la transacción administra la plataforma. Devuelven cifras por etapa o por causa; nunca títulos,
archivos ni quién los subió.

`failed` cuenta las fallas del periodo; `unresolved`, todas las que siguen pendientes, de
cuando sean: es lo que se reintenta. Una falla está «sin resolver» si es el último trabajo de su versión, la versión sigue fallida y
el documento no está archivado: la misma regla que usa el worker al reintentar.
"""

from django.db import migrations

ADMIN = """
    AND EXISTS (
      SELECT 1 FROM identity_user u
      WHERE u.id = app_current_user() AND u.is_active AND u.platform_role = 'admin'
    )"""

SQL = f"""
CREATE FUNCTION ingestion_open_jobs(p_lost_after interval)
RETURNS TABLE (stage text, jobs bigint, oldest timestamptz, stalled bigint)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
  SELECT j.stage::text, count(*), min(j.created_at),
         count(*) FILTER (
           WHERE j.lease_until < now()
              OR (j.stage = 'queued' AND j.lease_until IS NULL
                  AND j.updated_at < now() - p_lost_after)
         )
  FROM ingestion_job j
  WHERE j.stage NOT IN ('indexed', 'failed'){ADMIN}
  GROUP BY 1
  ORDER BY 1
$$;

CREATE FUNCTION ingestion_failures(p_since timestamptz)
RETURNS TABLE (error_code text, failed bigint, unresolved bigint, latest timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
  SELECT * FROM (
    SELECT j.error_code::text AS code,
           count(*) FILTER (WHERE j.finished_at >= p_since) AS failed,
           count(*) FILTER (
             WHERE v.status = 'failed' AND d.archived_at IS NULL
               AND NOT EXISTS (
                 SELECT 1 FROM ingestion_job later
                 WHERE later.version_id = j.version_id AND later.created_at > j.created_at
               )
           ) AS unresolved,
           max(j.finished_at) AS latest
    FROM ingestion_job j
    JOIN document_version v ON v.id = j.version_id
    JOIN document d ON d.id = v.document_id
    WHERE j.stage = 'failed'{ADMIN}
    GROUP BY 1
  ) causes
  WHERE failed > 0 OR unresolved > 0
  ORDER BY unresolved DESC, failed DESC, code
$$;

-- Solo lo indispensable para contar; nada de escritura.
GRANT SELECT ON ingestion_job TO motor_search;
-- Cambiar de dueño exige que el nuevo dueño pueda crear en el esquema; solo por este momento.
GRANT CREATE ON SCHEMA public TO motor_search;
ALTER FUNCTION ingestion_open_jobs(interval) OWNER TO motor_search;
ALTER FUNCTION ingestion_failures(timestamptz) OWNER TO motor_search;
REVOKE CREATE ON SCHEMA public FROM motor_search;
REVOKE ALL ON FUNCTION ingestion_open_jobs(interval), ingestion_failures(timestamptz)
  FROM PUBLIC;
GRANT EXECUTE ON FUNCTION ingestion_open_jobs(interval), ingestion_failures(timestamptz)
  TO motor_app, motor_migrator;
"""

REVERSE = """
DROP FUNCTION ingestion_failures(timestamptz);
DROP FUNCTION ingestion_open_jobs(interval);
REVOKE SELECT ON ingestion_job FROM motor_search;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("ingestion", "0012_search_functions"),
        ("library", "0006_version_status"),
    ]

    operations = [migrations.RunSQL(SQL, REVERSE)]
