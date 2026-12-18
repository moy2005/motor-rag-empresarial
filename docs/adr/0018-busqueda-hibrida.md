# 0018. Búsqueda híbrida autorizada

**Estado:** aceptada · **Fecha:** 2026-12-16

## Contexto

La fase 6 necesita una búsqueda sin LLM que sirva para la pantalla de búsqueda y, después, para el chat. Debe entender sinónimos (vectores de bge-m3, ADR 0003), encontrar palabras exactas y códigos como `INC-2041`, y nunca devolver un fragmento que la persona no puede leer (ADR 0010). Además, debe seguir funcionando cuando se agota la cuota de la IA (ADR 0016).

## Decisión

- **Tres listas, una sola respuesta.** Cada búsqueda corre tres consultas, cada una con hasta 50 candidatos:
  - **Por significado:** distancia coseno con el vector de la pregunta.
  - **Por palabras:** `content_tsv @@ consulta`, ordenada con `ts_rank_cd`. Basta con que el fragmento tenga cualquier palabra de la pregunta (OR): una pregunta completa casi nunca tiene todas sus palabras en un mismo fragmento.
  - **Por código:** solo si la pregunta trae uno. Es una expresión regular sobre `content` que acepta el código como palabra completa, con cualquier separador o ninguno. Usa el índice de trigramas (dentro de una función, ADR 0019).
- **Fusión en Python con RRF (`k = 60`).** Cada lista aporta 1/(60 + puesto). Los empates se resuelven por el mejor puesto y luego por el id, así que el orden es siempre el mismo. Fusionar en Python permite sumar la tercera lista y probar la regla con Hypothesis. Solo se fusionan ids ya autorizados: no se filtra nada en Python.
- **Diversificación:** como mucho 2 fragmentos por documento antes de pasar a otros. Lo que sobra va al final, en su orden.
- **Español sin acentos.** La configuración `es_motor_rag` copia `spanish` y pasa `unaccent` antes de sacar la raíz. `chunk.content_tsv` es una columna generada (`GENERATED ALWAYS … STORED`): PostgreSQL la recalcula y no puede desincronizarse, como prevé el plan. Tiene un índice GIN, y `content` otro GIN de trigramas.
- **Alcance en el SQL y RLS.** La biblioteca expone `readable_versions_sql(read)`: el SQL de las versiones activas que `ReadFilter` permite leer, armado con la misma traducción que usa su listado. La regla queda en un solo lugar en Python. Cada consulta de búsqueda filtra `version_id IN (…)` con él y corre dentro de `acting_as`, así que RLS vuelve a filtrar `chunk`, `chunk_embedding`, `document` y `page`. Una prueba demuestra que cada barrera detiene sola un documento restringido.
- **SQL en un Query Object** (`retrieval/infrastructure/queries.py`). Lee las tablas de `library` e `ingestion` sin importar sus modelos. El contrato de dependencias sigue limpio y el acoplamiento queda en un solo archivo, cubierto por pruebas.
- **HNSW con escaneo iterativo.** `hnsw.iterative_scan = strict_order` y `hnsw.ef_search = 100`, con `SET LOCAL`. Si el filtro de permisos descarta vecinos, HNSW sigue buscando en vez de devolver menos. Requiere pgvector 0.8 o más; la imagen trae la 1.0.
- **Sin IA, sigue la búsqueda léxica.** Si la IA no responde, no está configurada o se agotó su cuota, la búsqueda corre sin la lista por significado y el resultado indica la causa (`Degradation`). No se reintenta.
- **Páginas de cada fragmento:** salen de sus regiones en el PDF. Sin coordenadas (Markdown, o Word sin LibreOffice), solo se conocen si el documento tiene una página.

## Alternativas

- **Fusionar en SQL**, como el ejemplo del plan: una sola ida a la base, pero suma la lista de códigos con SQL más difícil de probar.
- **Consulta con AND (`websearch_to_tsquery`):** precisa, pero casi no encuentra nada con preguntas en lenguaje natural.
- **Repetir la regla de lectura en SQL propio:** sería una tercera copia de la regla, además de Python y RLS. Reusar la traducción de la biblioteca evita esa copia.
- **`department_id` en `chunk`:** acortaría la cadena de permisos, pero es una desnormalización. Descartada en la fase 6: la búsqueda ya cumple sin ella (ADR 0019 y `docs/evaluacion/fase-6.md`).

## Consecuencias

- Una búsqueda hace hasta 5 consultas: el modelo de vectores, las tres listas y el detalle de los fragmentos elegidos. Además llama una vez a la IA.
- **Costo de RLS:** cada fila pasa por la cadena de políticas (vector, fragmento, versión, documento), con unas seis llamadas a funciones de permisos por fragmento. Con el corpus de evaluación (99 fragmentos), la lista por significado tarda unos 0.2 s. Con 100,000 fragmentos tardaba de 9 a 18 s: el [ADR 0019](0019-velocidad-de-busqueda.md) lo resolvió sin quitar barreras.
- Los códigos de una o dos cifras («3 años») no se buscan como código, para no meter ruido. Sí se buscan los números de tres cifras o más, incluidos los años.
- Cambiar la configuración de texto exige recalcular la columna: es una migración.
