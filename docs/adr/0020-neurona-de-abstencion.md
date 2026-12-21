# 0020. «No encontré pasajes que respondan»: una neurona sobre las señales

**Estado:** aceptada · **Fecha:** 2026-12-17

## Contexto

La búsqueda siempre devuelve algo, aunque nada responda. El plan pide decir «no encontré» con una red propia pequeña, entrenada fuera de la aplicación con las señales de la evaluación y validada con preguntas que no vio. Debe caber en Render: sin librerías pesadas.

Hay 100 preguntas de referencia: 75 con respuesta y 25 sin ella (15 sin respuesta en el corpus y 10 cuya respuesta está en un documento que esa persona no puede leer).

## Decisión

- **Una neurona (regresión logística) sobre tres señales:** el parecido del mejor pasaje (`semantic_top`), cuánto le gana al segundo (`semantic_gap`) y la fuerza del mejor por palabras (`lexical_top`). Calcula la probabilidad de que ningún pasaje responda.
- **Entrenamiento fuera de la aplicación:** `python manage.py entrenar_abstencion` lee un reporte de `evaluar` y escribe `retrieval/infrastructure/abstencion.json`: 3 pesos, sus medias y escalas, el sesgo y el umbral, menos de 1 KB. Python puro, determinista. La aplicación solo lee el archivo.
- **Umbral con preguntas que no vio:** validación dejando una fuera. Se elige el umbral que más preguntas sin respuesta detecta con, como mucho, 5 % de falsas alarmas.
- **Solo un aviso.** La pantalla dice «No encontré pasajes que respondan claramente» y **sigue mostrando** los pasajes más parecidos. Si se equivoca, no esconde nada.
- **Solo con el mismo modelo de vectores.** Los pesos guardan con qué modelo se midieron las señales (`cloudflare/@cf/baai/bge-m3`). Con otro modelo, o sin la IA, la neurona no opina.

## Resultado

Validada dejando una fuera: detecta **10 de 25** preguntas sin respuesta con **0 falsas alarmas** en 75 con respuesta (AUC 0.88). En la evaluación real: abstención 0.40 (sin permiso 0.70, sin respuesta 0.20), 0 falsas.

## Alternativas

- **Más señales o una capa oculta:** con 100 ejemplos aprendían ruido. Siete señales daban un AUC de 0.86, peor que tres (0.88).
- **Umbral simple sobre el parecido:** AUC 0.85; detecta menos con las mismas falsas alarmas.
- **Sumar la puntuación del reranker** (`bge-reranker-base`): detecta 13 de 25 con 2 falsas alarmas, pero cuesta una llamada más por búsqueda (unos 340 ms y 1 neurona) y empeora el orden. Se descartó (ver el informe de la fase 6).
- **Esconder los resultados al abstenerse:** cada falsa alarma escondería una respuesta que sí existe.

## Consecuencias

- La meta de abstención correcta (≥ 0.90) no se cumple en la búsqueda. Las preguntas sin respuesta del corpus tratan temas muy cercanos a sus documentos: los números no distinguen «se parece» de «responde». Para eso hay que leer el pasaje, y eso lo hará el chat en la fase 7. En una prueba con `gpt-oss-20b`, se abstuvo bien en 3 de 3. La meta de 0.90 se mide en el chat.
- Para reentrenar: correr `evaluar`, luego `entrenar_abstencion --entrada` con ese reporte, y revisar la validación antes de confirmar el archivo. Desde la fase 8 también se reentrena con los votos «¿Te sirvió?», desde el panel de calidad ([ADR 0031](0031-reentrenar-con-votos.md)).
- Si cambia el modelo de vectores, la neurona se apaga hasta reentrenarla.
