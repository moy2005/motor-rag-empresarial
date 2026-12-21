# 0031. Reentrenar la neurona con los votos

**Estado:** aceptada · **Fecha:** 2026-12-21

## Contexto

La neurona de abstención (ADR 0020) se entrenó con las 100 preguntas de la evaluación. Los votos «¿Te sirvió?» guardan las señales de búsqueda de cada respuesta, sin la pregunta (ADR 0025). El plan pide volver a entrenarla con esos votos, y que la nueva solo reemplace a la anterior si mejora las métricas contra la línea base.

Los pesos vivían en un archivo del repositorio. En línea no se puede escribir el repositorio, y el entrenamiento, con un modelo dejado fuera por pregunta, tarda de segundos a minutos.

## Decisión

**Quién y dónde.** Quien administra lo pide desde el panel de calidad. El worker lo hace (tarea `insights.retrain_abstention`). Cada intento queda en `abstention_training`, solo con cifras: cuántos ejemplos, cómo le fue a la neurona nueva y a la anterior, y los pesos. El pedido queda en la bitácora. Solo hay uno en curso a la vez.

**Ejemplos.** Se juntan tres fuentes:
- **La línea base:** las señales de las 100 preguntas de la evaluación, solo números, en `retrieval/infrastructure/abstencion-ejemplos.json`. Las escribe `entrenar_abstencion` junto con los pesos. Solo cuentan si se midieron con el modelo de vectores de hoy.
- **Votos del chat:** «sí» dice que había respuesta. «No responde lo que pregunté» dice que no la había. Los demás «no» (incompleta, dato mal, otra cosa) no dicen si había respuesta y no se usan.
- **Votos de la búsqueda:** «sí» y «no».

Se usan los 150 votos más recientes de cada lado, y solo los medidos con el modelo de vectores de hoy. Hacen falta al menos 10 útiles.

**Regla para reemplazar.** La nueva se califica con validación dejando una fuera, como en el ADR 0020. La anterior se mide con los mismos ejemplos. La nueva solo se activa si su AUC es mayor y no pasa de 5 % de falsas alarmas. Si no hay neurona para el modelo de vectores de hoy, la línea base es no abstenerse: AUC 0.5.

**Cuál usa la búsqueda.** La última que se activó. Si nunca se ha activado una, la del archivo. Cada búsqueda pregunta cuál es con una consulta por índice, y los pesos se leen una vez por versión: el cambio aplica en todos los procesos sin reiniciar.

**Permisos.** `motor_worker` lee de los votos solo las columnas que el entrenamiento necesita. Nunca lee el comentario ni quién votó. Esto también reduce lo que la retención (ADR 0030) le había dado sobre `feedback`.

## Alternativas

- **Entrenar con un comando y confirmar el archivo:** así se hace con la evaluación, pero los votos están en la base de producción, y llevarlos al repositorio los sacaría de ahí.
- **Reentrenar solo, cada semana:** la nueva igual tiene que mejorar para activarse, pero un cambio en la búsqueda que nadie pidió es difícil de explicar. Puede agregarse después.
- **Usar todos los «no» como «no había respuesta»:** una respuesta incompleta sí respondía; enseñaría a callar cuando sí hay algo.

## Consecuencias

- El entrenamiento pasa de la evaluación a la búsqueda, que es la dueña de la neurona. `entrenar_abstencion` sigue igual, y ahora también escribe los ejemplos.
- La línea base se compara con su propio entrenamiento: favorece a la anterior y hace que reemplazarla sea más difícil, no más fácil.
- Con pocos votos, la nueva casi repite la línea base y lo normal es que no se active.
- Al cambiar de modelo de vectores, la neurona se apaga (ADR 0020) hasta reentrenarla con votos de ese modelo.
