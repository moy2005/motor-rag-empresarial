# Informe de la fase 7: chat con evidencia

Se completa con cada PR de la fase. Las mediciones usan el corpus de `evals/`, la IA real de Cloudflare y la base de desarrollo; nunca corren en CI.

## Respuesta extractiva (ADR 0021)

**Qué se mide.** Para cada pregunta con respuesta, si la frase elegida contiene la evidencia esperada del corpus. La evidencia es una frase corta («16 días», «El formato FIN-07 sirve para pedir un anticipo de viáticos.»). Se compara sin acentos ni mayúsculas.

**Ajustes probados** (75 preguntas con respuesta, frases de los 4 primeros pasajes):

| Variante | Primera frase correcta |
|---|---|
| Parecido de vectores de la frase sola | 54 |
| Más palabras compartidas (peso 0.2) | 56 |
| Frase con su sección delante | 60 |
| **Sección delante y palabras compartidas** | **61** |
| Además, omitir líneas que parecen títulos | 61 (sin cambio; no se adoptó) |

Mostrar también la mejor frase de otro pasaje sube de 61 a 64 las respuestas con la evidencia a la vista. Mostrarla solo cuando su puntuación queda cerca de la primera ganaba casi nada (62 o 63), así que se muestra siempre.

**Resultado con el código final**, búsqueda incluida:

| Tipo | Preguntas | Primera frase correcta | Alguna de las dos |
|---|---|---|---|
| Directa | 35 | 33 | 34 |
| Sinónimo | 20 | 15 | 15 |
| Código | 10 | 6 | 7 |
| Varias fuentes | 10 | 7 | 8 |
| **Total con respuesta** | **75** | **61 (81 %)** | **64 (85 %)** |

- **Techo:** en 69 de 75 la evidencia está en alguno de los 4 pasajes. Las 6 restantes dependen de la búsqueda, no de la elección de frase.
- **Fallas típicas:** una pregunta por código elige el título del documento, que contiene el código pero no responde; una tabla sin encabezado útil («16 días» en P001 queda debajo de otra frase de vacaciones).
- **Tiempo:** p50 1.2 s, p95 2.0 s. La búsqueda es unos 300 ms; el resto es la llamada a bge-m3 con las frases.
- **Costo:** unos 200,000 caracteres para las 100 preguntas, cerca de 55 neuronas: unas 0.5 por pregunta. La respuesta escrita costaría unas 20.

## Abstención con la frase

La puntuación de la mejor frase separa las preguntas sin respuesta mejor que las señales de la búsqueda:

| Señales (validación dejando una fuera) | Detectadas de 25 | Falsas alarmas de 75 | AUC |
|---|---|---|---|
| Las de la neurona actual (ADR 0020) | 10 | 0 | 0.88 |
| Solo la mejor frase | 13 | 3 | 0.94 |
| Mejor frase, `semantic_gap` y `lexical_top` | 15 | 3 | 0.94 |

Todavía no se cambia la neurona: hace falta medir el chat completo, con la respuesta escrita, antes de elegir sus señales.

## Visor de página (ADR 0022)

Se buscó cada frase citable del corpus en las líneas de su página:

| Origen | Frases | Ubicadas completas |
|---|---|---|
| PDF con texto | 272 | 272 |
| Word | 59 | 59 |
| Escaneo con OCR | 32 | 32 |

Otras 71 frases son de Markdown, que no tiene páginas: se muestran como texto. No gasta cuota de IA.

Esta medición mostró una frase cortada en la respuesta: un renglón que empezaba con número («5 días hábiles antes del viaje…») se tomaba por título. Se corrigió en la ingesta. Los resultados de arriba son anteriores a esa corrección.

## Respuesta escrita (ADR 0023)

Las 100 preguntas con `gpt-oss-20b`, las instrucciones `respuesta-v1` y 8 pasajes. Después, la comprobación de citas del código final sobre esas respuestas.

**Cuántos pasajes mandar.** Preguntas, de las 75 con respuesta, cuya evidencia completa está en los pasajes:

| Máximo por documento | 5 pasajes | 8 pasajes | 10 pasajes |
|---|---|---|---|
| 2 | 66 | 70 | 70 |
| **4** | 67 | **71** | 72 |

**Resultado:**

| Tipo | Preguntas | Mostró respuesta | No encontró | Descartada |
|---|---|---|---|---|
| Con respuesta | 75 | 71 | 3 | 1 |
| Sin respuesta o sin permiso | 25 | 0 | 25 | 0 |

- **Correctas:** las 71, leídas una por una contra la evidencia esperada. En 67, las frases citadas la incluyen completa.
- **«No encontré» con respuesta en el corpus:** en P036 y P056 la evidencia no estaba en los pasajes; en P008 sí estaba, en una tabla.
- **Descartada:** P001. El documento dice «12 días, más 2 por año» y el modelo calculó 16, que no está escrito en el pasaje citado.
- **Citas:** en 111 de 112 oraciones que afirman algo hay al menos una frase que las respalda (puntuación de 0.6 o más). Antes de comprobarlas, 27 de 116 venían sin cita y varias citaban un pasaje por otro.
- **Costo:** 27 neuronas en promedio, 40 como máximo. Primer texto: p50 0.4 s, p95 0.7 s. Respuesta completa: p50 0.5 s, p95 1.0 s, sin contar la búsqueda ni la comprobación de citas.

**Falla conocida: tablas en un solo renglón.** Al extraer la tabla de viáticos queda «Concepto Nacional Internacional Hospedaje 2,200 pesos 180 dólares Alimentos 750 pesos 70 dólares…». Para «¿Cuánto es el tope de alimentos en un viaje internacional?», las 4 respuestas dijeron «750 pesos o 70 dólares»; lo correcto es 70 dólares. Una regla sobre tablas en las instrucciones no cambió ninguna. El corpus no tiene preguntas de este tipo, así que los números de arriba no lo reflejan.

**Gasto de esta medición:** unas 3,800 neuronas, contando las pruebas de instrucciones.

## Gasto de cuota en la respuesta extractiva

Tres corridas con las 100 preguntas, unas 220 neuronas en total.
