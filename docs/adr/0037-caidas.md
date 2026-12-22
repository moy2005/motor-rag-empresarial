# 0037. Qué pasa cuando se cae un servicio

**Estado:** aceptada · **Fecha:** 2026-12-22

## Contexto

La fase 9 apagó y congeló cada servicio en una copia aparte de Docta ([resultados](../operacion/caidas.md)). Buscar y preguntar ya seguían sin la IA, pero aparecieron fallas:

- **Cloudflare congelado:** cada llamada esperaba 60 s. Una pregunta tardaba 2 minutos.
- **Valkey caído:** subir un documento daba error 500 después de guardarlo, y la persona lo habría subido dos veces.
- **PostgreSQL caído:** la página decía «Server Error (500)». Con HTMX no aparecía nada: el botón parecía no funcionar. Con la base congelada, la página esperaba sin límite.
- **Sin ninguna caída:** toda conexión en vivo se cortaba a los 5 s. `redis-py` 8 limita cada lectura a 5 s, lo mismo que Channels espera por turno. Una respuesta escrita que tardaba más quedaba a la mitad en la pantalla.

## Decisión

**Espera corta cuando hay una persona.** El vector de una búsqueda espera 4 s y los de las frases 6 s; después se sigue por palabras y códigos. La respuesta escrita espera 15 s sin recibir nada, y entender una pregunta que sigue a otra, 5 s. La ingesta conserva sus 60 s, porque corre en segundo plano.

**Pausa.** Tras dos fallas seguidas, el proceso deja de pedir vectores durante 30 s y responde sin la IA de inmediato. Luego prueba otra vez. Una sola falla no la activa: puede ser un tropiezo.

**Una tarea que no se pudo mandar no es un error de la persona.** `shared/infrastructure/queue.py` pregunta primero si Valkey responde (1 s). El documento queda en cola y la recuperación periódica lo manda después. Lo que nadie volvería a mandar (reintentar, reentrenar) avisa y no empieza.

**Conexiones en vivo.** El límite de lectura pasa a 15 s. La respuesta escrita usa una capa en memoria, porque no recibe avisos de otros procesos: así no depende de Valkey.

**Base de datos.** Conectarse espera 5 s como máximo. Una página propia responde 503 y no usa la base, la sesión ni los procesadores de contexto. `app.js` avisa cuando falla una petición de HTMX.

**`/health/ready` solo falla sin la base.** Sin Valkey responde 200 con `degraded`: reiniciar el servicio no lo arreglaría y dejaría a todos sin buscar.

## Alternativas

- **Una librería de «circuit breaker»:** otra dependencia para unas 30 líneas.
- **Compartir la pausa entre procesos con Valkey:** haría depender la IA de otro servicio. En Render hay un solo proceso.
- **Límite de 3 s para todo:** en las mediciones, una tanda normal de frases llegó a 5.6 s; se perdería calidad sin que nada estuviera caído.

## Consecuencias

- Con Cloudflare lento, algunas respuestas se eligen por palabras aunque la IA hubiera contestado después. La pantalla lo dice.
- Una consulta que ya había empezado cuando la base se congela no tiene límite propio; sí lo tiene si se corta la red (10 s).
- Un documento subido sin Valkey puede tardar unos 10 minutos en empezar a prepararse cuando vuelve.
