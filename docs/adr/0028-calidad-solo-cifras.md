# 0028. Calidad: solo cifras, nunca el texto

**Estado:** aceptada · **Fecha:** 2026-12-20

## Contexto

La fase 8 pide un panel de calidad: preguntas sin respuesta y votos de «¿Te sirvió?». Ver el texto de las preguntas sin respuesta ayudaría a saber qué documentos faltan. Pero las preguntas y los comentarios los escriben las personas y pueden traer datos privados. Hoy solo los ve quien los escribió (RLS, ADR 0010), y quien administra la plataforma no ve contenido (PLAN, roles).

## Decisión

**El panel muestra solo cifras.** Lo decidió la persona responsable del proyecto. Nadie, ni la administración, ve el texto de una pregunta ni de un comentario desde aquí.

- **Sin respuesta:** por día, las respuestas con frases del documento, una por pregunta, separadas en respondidas, sin respuesta clara y sin documentos.
- **¿Les sirven?:** votos sí y no de las frases del documento, la respuesta escrita y la búsqueda.
- **Motivos del «no»:** cuántos de cada uno, y cuántos traen comentario. El comentario no sale de la base.
- **Respuesta escrita:** cómo terminan: respondidas, descartadas por no poder comprobarse, detenidas, sin cupo o fallidas.

Tres funciones nuevas, `chat_answers_by_day`, `chat_votes_by_day` y `search_votes_by_day`, cuentan como `chat_questions_by_day` (ADR 0027): corren como `motor_search` y responden solo a una persona activa que administra la plataforma. Devuelven cifras por día de la cuota, en UTC.

Un voto cuenta en el día de su respuesta: `feedback` no guarda cuándo se votó. En la búsqueda sí, y cuenta ese día.

## Alternativas

- **Texto sin nombre para la administración:** dice qué falta documentar, pero una pregunta puede identificar a quien la hizo («mi incapacidad de marzo»).
- **Texto para la persona responsable del departamento elegido:** casi ninguna pregunta se limita a un departamento, y quien pregunta no sabe que alguien más la leerá.
- **Mostrar la última evaluación:** el panel no puede leer el módulo de evaluación (ADR 0001), y la imagen de producción no lleva sus resultados. Siguen en `docs/evaluacion/`.

## Consecuencias

- Para saber qué falta documentar, la administración ve cuántas preguntas quedan sin documentos, no cuáles. Si un día se quiere el texto, hace falta el permiso de quien pregunta y otro ADR.
- `motor_search` ahora puede leer `feedback` y `search_feedback`, solo a través de sus funciones.
- Con pocas personas, una cifra por día puede dar pistas de quién votó. Es lo mismo que ya muestra el panel de uso.
