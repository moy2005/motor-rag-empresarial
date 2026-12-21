# 0029. Operación: cifras de trabajos y reintento por causa

**Estado:** aceptada · **Fecha:** 2026-12-20

## Contexto

La fase 8 pide un panel de operación: trabajos, colas y reindexación. Hoy, cuando una versión falla porque se agotó la cuota de la IA, solo quien la subió puede reintentarla, documento por documento. Si la cuota se agota a media tarde, al día siguiente quedan muchas versiones fallidas y nadie ve cuántas.

Quien administra la plataforma no ve el contenido de los documentos (PLAN, roles), y la tabla `ingestion_job` solo muestra los trabajos de los documentos que cada quien puede leer (RLS).

## Decisión

**Pantalla «Operación» en Gestión, solo para administración, con cifras y causas, sin documentos.**

- **¿Se está procesando todo?** Trabajos abiertos por etapa, cuántos están detenidos (su plazo venció o su mensaje se perdió) y desde cuándo espera el más antiguo.
- **¿Funciona la cola?** Mensajes que esperan en Valkey y cuántos workers responden. Si Valkey no responde, la pantalla lo dice en vez de fallar; ninguna pregunta tarda más de un segundo.
- **¿Qué falló?** Fallas por causa en el periodo, y cuántas versiones siguen fallidas, de cualquier fecha.

Dos funciones nuevas, `ingestion_open_jobs` e `ingestion_failures`, cuentan como las de los paneles de uso y calidad (ADR 0027 y 0028): corren como `motor_search` y solo responden a una persona activa que administra la plataforma. No devuelven títulos, archivos, departamentos ni quién subió nada.

**Reintento por causa.** Para las causas que no están en el archivo (cuota agotada, IA sin configurar, respuesta inesperada de la IA, demasiados intentos), la pantalla ofrece «Reintentar»: vuelve a procesar todas las versiones que siguen fallidas por esa causa. Una versión cuenta si su último trabajo falló por esa causa, sigue fallida y su documento no está archivado. Un PDF dañado no se ofrece: fallaría igual.

El reintento lo hace el worker (tarea `ingestion.retry_failed`), que ya tiene permiso para cambiar el estado de las versiones (ADR 0015). La aplicación web solo deja el evento `ingestion.retry_requested` en la bitácora, con la causa y cuántas versiones eran, y manda la tarea cuando se confirma la transacción. Los trabajos nuevos quedan a nombre de quien administra.

## Alternativas

- **Lista de trabajos con su documento:** ayuda a encontrar un caso, pero la administración vería títulos de documentos que no puede leer. Quien subió el archivo ya ve su detalle en la biblioteca.
- **Reintento automático cuando se renueva la cuota:** gasta la cuota del día siguiente sin que nadie lo decida.
- **Dar a `motor_app` permiso para reabrir versiones:** la aplicación web podría cambiar versiones de documentos que no se pueden leer. El worker ya tiene ese permiso.
- **Leer la cola con la API de inspección de Celery:** solo ve las tareas que un worker ya tomó. La longitud de la lista en Valkey dice cuántas esperan.

## Consecuencias

- `motor_search` puede leer `ingestion_job`, solo a través de sus funciones.
- Cada reintento gasta cuota de la IA. La pantalla lo avisa y la bitácora dice quién lo pidió.
- Un reintento con la cuota aún agotada vuelve a fallar por la misma causa. No hace daño, y la versión queda otra vez como pendiente.
- La bitácora tiene un grupo nuevo, «Procesamiento».
