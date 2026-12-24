# 0039. Todo Docta en un contenedor para el plan gratuito

**Estado:** aceptada · **Fecha:** 2026-12-23 · Reemplaza el adaptador embebido del [ADR 0008](0008-trabajos-en-segundo-plano.md)

## Contexto

Render gratis da un solo servicio con 512 MB y una décima de procesador, sin workers ni tareas programadas, y lo duerme tras 15 minutos sin visitas. El ADR 0008 preveía para ese caso un segundo adaptador que tomara trabajos de la base. Obligaba a rehacer lo que ya hace Celery: reintentos con espera, tareas periódicas, estado en «Operación» y avisos en vivo entre procesos. Además, el worker necesita otra conexión, con el rol `motor_worker`, que la web no debe tener (ADR 0015).

## Decisión

- **Un contenedor con los mismos programas de siempre:** Valkey, el worker y la web, que enciende `infra/unico/arrancar.sh`. Es la última etapa del `Dockerfile` (`single`). No hay un segundo camino de código: lo que se prueba en local es lo que corre en línea. Se quita la variable `JOB_DISPATCHER`, que nadie usaba.
- **La web enciende primero**, y el worker cuando ella ya atiende. Con una décima de procesador, encender los dos a la vez subía la espera de menos de 50 a 72 segundos.
- **El worker usa un hilo y procesa un documento a la vez.** Lo periódico corre en otro hilo suyo (`BEAT_IN_WORKER`), sin el proceso de 100 MB de `--beat`. Al encender corre todo lo periódico una vez, porque el servicio dormido olvida cuándo tocaba.
- **Conteo de tokens propio.** El tokenizador de Hugging Face ocupaba cerca de 300 MB y el sistema mataba al worker al preparar el primer documento. Se conserva para limpiar el texto y separar palabras; la partición de cada palabra se calcula con una tabla de unos 65 MB. Da los mismos tokens en las mismas posiciones: una prueba lo compara con el original, y en 1,018 textos no hubo diferencias.
- **Si muere el worker, se enciende otra vez** sin tocar la web. Si muere la web o Valkey, termina el contenedor con error y el alojamiento lo reinicia.
- **CI enciende esa imagen** con el tope de 512 MB, procesa 40 documentos y provoca cada caída (`tests/unico/probar.sh`).

## Medido con 512 MB y 0.1 de procesador

| Qué | Resultado |
|---|---|
| Despertar, hasta la primera respuesta | 43, 48 y 49 s en tres intentos; 72 s al encender todo a la vez |
| Memoria en reposo / pico procesando 40 documentos | 256 / 303 MB |
| Preparar un documento corto de ejemplo, con IA simulada | 1 a 2 s |
| Página de entrada mientras se procesan documentos | 0.1 a 1 s |

Es una simulación en una computadora local. Los tiempos reales, con Neon y Workers AI, se miden en Render en esta misma fase.

## Alternativas

- **Adaptador embebido sobre la base (ADR 0008):** ahorra los 14 MB de Valkey, pero duplica reintentos, horarios y avisos, y obliga a darle a la web la conexión que omite RLS.
- **Valkey en otro servicio gratuito:** suma otra cuenta, otro límite y otra espera de red.
- **Solo la web, y procesar documentos desde GitHub Actions:** una subida tardaría minutos u horas en estar lista.
- **`sentencepiece` para contar tokens:** también es ligero, pero suma una dependencia y otro archivo por descargar.

## Consecuencias

- La web y el worker comparten contenedor y usuario del sistema. La web no recibe la conexión del worker, así que RLS sigue deteniendo una consulta mal hecha o una inyección de SQL. **No detiene a quien logre ejecutar código en la web:** podría leer la memoria o el entorno del worker. En `compose.yaml` siguen separados.
- Sin el extractor aislado (ADR 0017), los archivos se leen dentro del worker y no hay Word ni OCR. En línea solo habrá documentos ficticios.
- Lo que está en la cola de Valkey se pierde al dormir. Los documentos no: su estado vive en la base y la recuperación los retoma. Un reentrenamiento interrumpido hay que pedirlo de nuevo.
- Mientras Docta está despierta, lo periódico consulta la base cada 5 minutos y Neon no se duerme. Al dormirse Docta, también descansa Neon.
