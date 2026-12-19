# 0021. Respuesta extractiva: la frase que responde, sin generar texto

**Estado:** aceptada · **Fecha:** 2026-12-17

## Contexto

El plan pide que el chat responda en **modo extractivo** como opción normal: marcar la frase de los documentos que mejor responde, con bge-m3 y sin generar texto. La respuesta escrita con `gpt-oss-20b` cuesta unas 20 neuronas por pregunta y la cuota gratuita es de 10,000 al día; queda como opción aparte, en otro PR.

Una respuesta extractiva no puede inventar nada: cada palabra está en un documento que la persona puede leer.

## Decisión

- **De la búsqueda a las frases.** Se toman los 4 primeros pasajes de la búsqueda autorizada (ADR 0018) y se cortan en frases: fin de frase o salto de línea. Se omiten títulos, bordes de tabla y piezas de menos de tres palabras. Una fila de tabla se lee sin sus bordes y con los nombres de sus columnas (ADR 0024).
- **Puntuación.** Parecido de vectores entre la pregunta y la frase, **con su sección delante** («Días por antigüedad: 3 años · 16 días»), más 0.2 × la parte de las palabras de la pregunta que aparecen en la frase. Todo en una sola llamada a bge-m3: unas 0.5 neuronas por pregunta.
- **Dos frases:** la mejor y la mejor de otro pasaje. Cada una se muestra con la frase anterior y la siguiente del mismo párrafo, y la elegida resaltada.
- **La cita guarda la posición**, no el texto: `chunk`, `start` y `end` sobre `chunk.content`. El fragmento no cambia nunca, así que la posición no se desfasa. También guarda la puntuación, para entrenar después la abstención del chat.
- **Sin la IA**, las frases se eligen solo por palabras compartidas y la pantalla lo avisa.
- **«No encontré»:** sin pasajes legibles, no hay frases. Si la neurona de la búsqueda (ADR 0020) cree que nada responde, se muestran las frases con el aviso «No encontré una respuesta clara».
- **Fuentes que cambian.** Al abrir una conversación se vuelven a leer los fragmentos citados con los permisos actuales y solo en versiones vigentes. Si falta uno, se oculta **toda** la respuesta y se pide volver a preguntar (PLAN, 5). Si la versión se borra, la base deja la cita sin fragmento (`ON DELETE SET NULL`) y pasa lo mismo.
- **Segunda barrera.** RLS en `conversation`, `message` y `citation`: cada quien ve y escribe solo lo suyo. Una cita solo se puede guardar si apunta a un fragmento que esa persona puede leer en ese momento.

## Resultado

Con las 100 preguntas de referencia y la IA real (`docs/evaluacion/fase-7.md`), de las 75 que tienen respuesta:

- la primera frase contiene la evidencia esperada en **61** (81 %);
- alguna de las dos frases mostradas, en **64** (85 %).

En 69 de las 75 la evidencia está en alguno de los 4 pasajes: ese es el techo de este método. Tiempo total, búsqueda incluida: p50 1.2 s y p95 2.0 s.

## Alternativas

- **La frase sola, sin su sección:** 54 de 75. Una fila de tabla o una frase corta no se parecen a la pregunta sin su título.
- **Solo palabras compartidas:** no entiende sinónimos; se usa solo cuando la IA no responde.
- **Mostrar siempre más pasajes o párrafos enteros:** más texto para leer y la frase que responde se pierde. La búsqueda ya ofrece eso.
- **Guardar el texto de la frase en la cita:** se desincronizaría del fragmento sin ganar nada, porque el fragmento no cambia.

## Consecuencias

- El modo extractivo no gasta la cuota del chat; una pregunta cuesta lo mismo que dos búsquedas.
- La pregunta de seguimiento se busca tal cual. «¿Y en el quinto año?» no lleva el contexto de la anterior: reescribirla necesita el modelo de chat (otro PR de la fase 7).
- La puntuación de la mejor frase separa bien las preguntas sin respuesta (AUC 0.95 sola). Sumada a la neurona, detecta 15 de 25 con 3 falsas alarmas, contra 10 de 25 hoy. Se medirá con la evaluación del chat.
