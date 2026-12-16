# 0016. Vectores: almacenamiento, reutilización y fallas de la IA

**Estado:** aceptada · **Fecha:** 2026-12-16

## Contexto

El PR 3 de la fase 5 guarda un vector de bge-m3 por fragmento (ADR 0003). Cloudflare da 10,000 neuronas diarias para desarrollo y producción juntos (ADR 0011). Una versión nueva suele repetir casi todo el texto de la anterior, y un trabajo interrumpido no debe pagar dos veces los mismos vectores. La regla del modelo de datos pide un ADR para cada desnormalización nueva.

## Decisión

- **`chunk.content_hash`** guarda el SHA-256 de `content`. Antes de llamar a la IA se buscan vectores del mismo modelo para textos idénticos, de cualquier versión, y se copian. La base exige `content_hash = sha256(content)` con una restricción `CHECK`: no puede desincronizarse. El worker omite RLS, así que puede reutilizar vectores de otro departamento; el vector se copia y el texto ya está en el fragmento nuevo, así que no se expone nada.
- **Solo se vectoriza lo que falta**, en lotes de 32, y cada lote se guarda en su propia transacción. Si los fragmentos de un reintento son iguales a los guardados, se conservan con sus vectores.
- **Columna `vector(1024)` propia** (`VectorField`, unas 30 líneas), sin el paquete `pgvector` de Python, que arrastra numpy. El vector viaja como texto `[…]` y PostgreSQL lo convierte.
- **Un modelo activo.** bge-m3 queda registrado por migración con un id fijo y activo; un índice único parcial impide dos activos. El índice HNSW (`vector_cosine_ops`, m=16, ef_construction=64) es parcial y cubre solo los vectores de ese modelo. Un modelo nuevo trae su propio índice al reindexar (fase 8).
- **Fallas de la IA:**
  - Red, límite por minuto (429) o error 5xx: transitoria. Celery reintenta con espera creciente.
  - Cuota diaria agotada (código 4006 de Cloudflare): el documento falla con la causa y la hora en que se renueva. Reintentar antes solo gastaría intentos.
  - Credenciales ausentes o rechazadas, o una respuesta con otro número de vectores o de dimensiones: falla permanente con su explicación.
- **`AI_PROVIDER=fake`** da vectores deterministas sin red: palabras repartidas por hash. Las pruebas automáticas siempre lo usan. Sirve para probar el flujo, no la calidad de la búsqueda.

## Alternativas

- **Paquete `pgvector` de Python:** más funciones, pero suma numpy a la imagen para algo que hoy son dos conversiones de texto.
- **Columna generada para la huella:** PostgreSQL exige funciones inmutables y `convert_to` no lo es. Por eso la huella se escribe al insertar y la base la verifica.
- **Reintentar también la cuota agotada:** los trabajos se quedarían horas en cola sin avisar a nadie.

## Consecuencias

- Una versión nueva solo paga los fragmentos que cambiaron.
- Una página vacía o una versión idéntica no llama a la IA.
- Cambiar de modelo de vectores exige reindexar y crear su índice parcial.
- Vectorizar un documento depende de Cloudflare. Sin cuota, la versión anterior sigue activa.
