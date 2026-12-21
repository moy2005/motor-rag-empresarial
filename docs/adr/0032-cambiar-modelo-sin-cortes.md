# 0032. Cambiar de modelo de vectores sin detener la búsqueda

**Estado:** aceptada · **Fecha:** 2026-12-21

## Contexto

Cada fragmento tiene su vector en `chunk_embedding`, junto con el modelo que lo calculó. Hasta ahora la búsqueda y la ingesta usaban un modelo fijo en el código (bge-m3), y `embedding_model.is_active` solo podía estar en uno.

Para cambiar de modelo habría que sacar los vectores de todos los fragmentos con el modelo nuevo. Si la búsqueda cambiara antes de terminar, durante horas no encontraría por significado. El cierre de la fase 8 pide cambiar de modelo sin interrumpir el servicio.

## Decisión

**Dos modelos a la vez.** Por proveedor hay un modelo **activo**, el que usan la búsqueda, la ingesta y la evaluación, y a lo más un **candidato**, el que se prepara. La base garantiza las dos reglas, y que el candidato nunca sea el activo.

**Preparar.** Quien administra elige el candidato en «Operación». El worker le saca vectores a los fragmentos de las versiones vigentes que no los tienen:
- En lotes, máximo 20 por corrida. Corre cada 10 minutos y en cuanto se elige.
- Si la IA falla o se acaba la cuota del día, la siguiente corrida sigue donde quedó.
- Un texto que ya tiene vector con ese modelo se reutiliza sin gastar.
- Un candado en la base evita que dos workers gasten doble.
- La pantalla muestra el avance: cuántos fragmentos vigentes ya tienen vector. Lo cuenta una función de la base que solo responde a quien administra y que solo puede leer ids, nunca un vector.

Mientras se prepara, todo sigue con el activo.

**Cambiar.** Solo se ofrece cuando el candidato tiene todos los vectores. En una sola transacción, el candidato pasa a ser el activo. Cada búsqueda pregunta cuál es el activo, así que el cambio aplica en todos los procesos sin reiniciar. Una búsqueda que ya había empezado termina con el anterior, porque su vector y su consulta usan el mismo modelo.

Si el worker publicó una versión con el anterior justo durante el cambio, el siguiente relleno le saca vectores con el activo.

**Volver.** El anterior conserva sus vectores. Prepararlo otra vez solo rellena lo que se publicó desde el cambio.

**Qué modelos.** Solo los de `EMBEDDING_CHOICES`, todos de 1024 dimensiones como la columna. Para Cloudflare son bge-m3 y Qwen3-Embedding-0.6B, ambos multilingües y en el plan gratuito. Cada uno llega con su índice HNSW parcial en una migración, porque el worker no puede crear índices.

Las tres acciones (preparar, dejar de preparar y cambiar) quedan en la bitácora.

## Alternativas

- **Detener la búsqueda y reindexar:** es más simple, pero es justo lo que el plan prohíbe.
- **Que la ingesta también vectorice con el candidato:** las versiones nuevas llegarían listas, pero cada documento gastaría el doble mientras dure el cambio, y una falla del candidato podría frenar una publicación. El relleno periódico lo alcanza en minutos.
- **Una columna o tabla por modelo:** permitiría dimensiones distintas, pero son tablas, permisos y políticas de RLS nuevas por modelo. Con 1024 en común, basta el índice parcial.
- **Borrar los vectores del anterior al cambiar:** liberaría espacio, pero volver costaría otra vez todas las neuronas. Se puede hacer a mano si la base se llena.

## Consecuencias

- Preparar un modelo gasta neuronas como volver a subir todos los documentos. Se cuentan como ingesta en el panel de uso y respetan el límite diario.
- La neurona de abstención es de un modelo (ADR 0020). Al cambiar, se apaga hasta reentrenarla con votos de ese modelo (ADR 0031).
- Las frases del chat se siguen comparando con bge-m3: se comparan entre ellas, no con lo guardado, y sus umbrales se calibraron con ese modelo.
- Mientras se prepara un candidato, la base guarda dos vectores por fragmento.
