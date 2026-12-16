# 0015. Ingesta: trabajos en la base y rol propio del worker

**Estado:** aceptada · **Fecha:** 2026-12-15

## Contexto

La fase 5 lee el contenido de cada versión fuera de la petición web. Ese proceso debe leer archivos de todos los departamentos, pero Row-Level Security solo deja ver lo que la persona fijada con `acting_as` puede leer. El ADR 0010 ya pedía un rol distinto para los workers, sin decir cuál.

## Decisión

- **Rol `motor_worker` con `BYPASSRLS`.** Solo lo usa el proceso de Celery. Sus permisos se otorgan tabla por tabla en las migraciones: lee documentos, versiones y archivos; actualiza el estado de las versiones; escribe páginas y trabajos. No toca accesos, personas ni bitácora.
- **El código del worker entra con `SET LOCAL ROLE motor_worker`** dentro de su transacción. La aplicación web se conecta como `motor_app`, que no es miembro de ese rol: si intentara usarlo, la base lo rechaza. Las pruebas corren como `motor_migrator`, que sí es miembro, para probar el mismo camino.
- **El trabajo vive en `ingestion_job`** y se crea en la misma transacción que la versión. Celery solo recibe su id, con `transaction.on_commit`. Si Redis pierde el mensaje o el worker muere, una tarea periódica retoma los trabajos cuyo plazo venció. Cada etapa es idempotente: repetirla reemplaza lo que dejó, no lo duplica.
- **Una versión nueva se publica al terminar de procesarse.** Hasta entonces la anterior sigue activa. Si dos versiones terminan en desorden, queda activa la de número mayor.
- **La biblioteca no conoce la ingesta.** Al crear una versión envía la señal `ingestion_requested`; la ingesta la escucha y crea el trabajo. La ingesta usa la biblioteca solo por su `api.py`.
- **La extracción corre dentro del worker** hasta el PR 4 de esta fase, que la mueve a un contenedor sin red ni root.

## Alternativas

- **Que el worker use `acting_as` con quien subió el archivo:** falla si esa persona pierde el acceso antes de terminar, y mezcla permisos de personas con los de un proceso.
- **Una variable de sesión que active una política especial:** cualquier rol podría fijarla, incluida la aplicación web.
- **Dar `BYPASSRLS` a `motor_app`:** anula la segunda barrera.

## Consecuencias

- Un error en el worker puede leer contenido de cualquier departamento. Por eso el worker no atiende peticiones de personas y la extracción de archivos no confiables pasa a un contenedor aislado.
- En una base existente hay que crear el rol una vez (ver [arranque](../operacion/arranque.md)).
