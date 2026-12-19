# 0025. «¿Te sirvió?» y elegir dónde buscar

**Estado:** aceptada · **Fecha:** 2026-12-19

## Contexto

La neurona de abstención se entrenó con 100 preguntas escritas para evaluar (ADR 0020). Para mejorar necesita ejemplos de uso real: con qué señales se encontró algo y si sirvió. La búsqueda, hasta hoy, no guarda nada de lo que se busca, y conviene que siga así.

Además, una pregunta como «¿cuál es el tope?» puede tener respuesta en varios departamentos. La persona suele saber en cuál buscar.

## Decisión

**Opiniones en el chat**

- Una por respuesta, tabla `feedback`: sirvió o no y, solo si no, un motivo y un comentario opcionales. Se puede cambiar; cuenta la última. La extractiva y cada versión escrita tienen la suya.
- Solo se valora lo que muestra contenido (`answered` y `unclear`), no los avisos.
- `retrieval_run` guarda las señales de la búsqueda de cada respuesta extractiva: 12 números y el modelo de vectores. Con su opinión forman un ejemplo.

**Opiniones en la búsqueda**

- **Buscar sigue sin guardar nada.** Las señales viajan en la página, firmadas, con un identificador, la persona y un día de vigencia. Solo si la persona vota llegan a `search_feedback`.
- La firma impide inventar o cambiar las señales, y el identificador hace que votar dos veces desde la misma página cambie el voto en vez de sumar otro.
- **Nunca se guarda la pregunta**, ni su hash, ni los pasajes.

**Dónde buscar**

- Cada pregunta guarda los departamentos elegidos en `message_department`. Sin filas significa «en todos».
- La respuesta escrita y sus otras versiones usan los mismos. La siguiente pregunta los propone marcados.
- **Elegir limita, nunca da permiso:** se suma en el SQL a la regla de lectura, y RLS se aplica igual (ADR 0010 y 0018).

Las cuatro tablas tienen RLS: cada quien ve y escribe solo lo suyo. La base exige además que los departamentos vayan en una pregunta, y las opiniones y señales en una respuesta.

## Alternativas

- **Guardar cada búsqueda para poder votarla después:** deja un historial de lo que busca cada persona, casi todo sin voto.
- **Guardar las señales dentro de `feedback`:** la opinión llega después y habría que recalcularlas con documentos que quizá ya cambiaron.
- **Guardar el texto de la pregunta con el voto de búsqueda:** ayudaría a ver qué falta documentar, pero el entrenamiento no lo necesita.
- **Un solo alcance por conversación:** obliga a empezar otra conversación para cambiarlo.

## Consecuencias

- El reentrenamiento llega en la fase 8 y debe leer votos de todas las personas. Necesitará un permiso de base propio, de solo lectura y sin comentarios.
- Solo cuentan como ejemplo de abstención las opiniones de la búsqueda y de la respuesta extractiva. Las de la respuesta escrita dicen cómo escribió el modelo, no si se encontró algo.
- Un «No» no siempre significa «no estaba»: puede ser un dato viejo. El motivo permite separarlos en el chat; en la búsqueda no se pregunta.
- Sin JavaScript, la búsqueda se repite después de votar y se puede votar otra vez. Serían dos ejemplos iguales; se acepta.
- Las respuestas anteriores a este cambio se pueden valorar, pero no tienen señales y no sirven de ejemplo.
