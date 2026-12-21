# 0030. Reglas por departamento: retención y modelo que escribe

**Estado:** aceptada · **Fecha:** 2026-12-20

## Contexto

La fase 8 pide políticas de retención y modelos permitidos por departamento. El plan, en privacidad, pide además poder bloquear por departamento el envío a un proveedor externo y definir cuánto se guardan las conversaciones.

Una conversación es de una persona, no de un departamento: puede citar documentos de varios. Y todo corre en Cloudflare Workers AI. El modelo de búsqueda (`bge-m3`) es indispensable: sin él no hay búsqueda por significado. El único que se puede apagar sin romper nada es el que escribe la respuesta (`gpt-oss-20b`, ADR 0023), que recibe el texto de los pasajes.

## Decisión

Lo decidió la persona responsable del proyecto. Cada departamento tiene dos reglas, que solo cambia quien administra la plataforma, en la página del departamento. Cada cambio queda en la bitácora (`access.department_rules_changed`).

**Retención.** Cuántos días se guardan las conversaciones que citan sus documentos: 30, 90, 180, 365 o sin límite (lo que tienen hoy todos). Una conversación se borra cuando pasa el plazo más corto de los departamentos que cita, contado desde su último mensaje. Si no cita nada, usa el plazo general `CHAT_RETENTION_DAYS`; sin valor, no vence. Una cita cuyo documento ya se borró no cuenta.

Se borra todo: la conversación, sus mensajes, citas, votos y registros de búsqueda y escritura. Lo hace el worker cada 6 horas (tarea `chat.purge_expired`), en lotes de 200. Para eso `motor_worker` puede leer y borrar esas tablas y leer `department`; no puede crear ni cambiar ninguna.

**Modelo que escribe.** Si un departamento no lo permite, el texto de sus documentos nunca se manda al modelo. Sus pasajes se siguen buscando y mostrando como frases exactas. Si todos los pasajes encontrados son de departamentos que no lo permiten, la respuesta escrita termina con el estado nuevo «bloqueada» y no se llama al modelo. La regla se lee en cada respuesta: un cambio aplica desde la siguiente.

## Alternativas

- **Retención por persona:** el plazo más corto de los departamentos a los que pertenece. Es más simple, pero alguien de Legal y RH tendría el plazo de Legal aunque solo pregunte de RH, y no protege el texto de cada departamento.
- **Un solo plazo general:** no cumple lo que pide el plan.
- **Bloquear toda la respuesta si un pasaje es de un departamento bloqueado:** más estricto, pero se bloquea más seguido sin proteger nada más.
- **Elegir otro proveedor por departamento:** fuera del presupuesto de $0.

## Consecuencias

- Al borrar una conversación también se borran sus votos: dejan de contar en el panel de calidad y en el reentrenamiento de la neurona.
- Lo que gasta la IA (`ai_call`) se queda: no tiene texto ni dice qué se preguntó.
- La purga no queda en la bitácora: el worker no escribe en ella. El registro del worker dice cuántas borró, sin más datos.
- La consulta que encuentra las vencidas une tablas de la biblioteca, la ingesta y el acceso, como las funciones de los paneles (ADR 0029).
