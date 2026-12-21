"""Lo que borra la retención (ADR 0030). Corre con el rol del worker, que omite RLS: debe ver
las conversaciones de todos."""

from datetime import datetime
from uuid import UUID

from django.db import connection

# El plazo de una conversación: el más corto de los departamentos que cita; sin plazo, si
# ninguno tiene; el general, si no cita nada. Una cita cuyo documento se borró no cuenta.
_EXPIRED = """
WITH cited AS (
  SELECT m.conversation_id AS id, min(d.retention_days) AS days
  FROM message m
  JOIN citation ci ON ci.message_id = m.id
  JOIN chunk ch ON ch.id = ci.chunk_id
  JOIN document_version v ON v.id = ch.version_id
  JOIN document doc ON doc.id = v.document_id
  JOIN department d ON d.id = doc.department_id
  GROUP BY 1
),
due AS (
  SELECT c.id, c.created_at,
         CASE WHEN cited.id IS NULL THEN %(general)s::int ELSE cited.days END AS days
  FROM conversation c
  LEFT JOIN cited ON cited.id = c.id
)
SELECT due.id
FROM due
WHERE due.days IS NOT NULL
  AND (
    SELECT coalesce(max(m.created_at), due.created_at)
    FROM message m WHERE m.conversation_id = due.id
  ) < %(now)s - make_interval(days => due.days)
ORDER BY due.id
LIMIT %(limit)s
"""

# Lo que cuelga de un mensaje, antes que el mensaje. Ninguna llave borra en cascada en la base.
_CHILDREN = (
    "feedback",
    "retrieval_run",
    "generation_run",
    "citation",
    "message_department",
)


class DjangoRetention:
    def expired(self, now: datetime, general_days: int | None, limit: int) -> list[UUID]:
        with connection.cursor() as cursor:
            cursor.execute(_EXPIRED, {"now": now, "general": general_days, "limit": limit})
            return [row[0] for row in cursor.fetchall()]

    def delete(self, conversation_ids: list[UUID]) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id FROM message WHERE conversation_id = ANY(%s)", [conversation_ids]
            )
            messages = [row[0] for row in cursor.fetchall()]
            for table in _CHILDREN:
                cursor.execute(f"DELETE FROM {table} WHERE message_id = ANY(%s)", [messages])  # noqa: S608
            cursor.execute("DELETE FROM message WHERE id = ANY(%s)", [messages])
            cursor.execute("DELETE FROM conversation WHERE id = ANY(%s)", [conversation_ids])
