# 0019. Velocidad de la búsqueda con permisos

**Estado:** aceptada · **Fecha:** 2026-12-16

## Contexto

El plan pide que una búsqueda tarde menos de 500 ms (p95) con 100,000 fragmentos, sin quitar ninguna de las dos barreras de permisos (ADR 0010). La primera medición, con la base de carga (`docs/operacion/carga.md`), dio entre 9 y 18 s por búsqueda. Hubo tres causas:

1. **Políticas que no se integran.** Cada fila de `document` llamaba a `library_document_readable`. PostgreSQL no puede integrar en la consulta una función SQL con subconsultas, así que la ejecutaba documento por documento: 1.2 s solo para ver 2,000 documentos, y la cadena (vector → fragmento → versión → documento) lo repetía.
2. **JIT.** Las políticas suman cientos de subconsultas y el planificador sobreestima su costo. Compilar con JIT tomaba 7.5 s de una consulta de 7.8 s.
3. **Índices que RLS no deja usar.** En una tabla con RLS, PostgreSQL solo usa un índice antes de las políticas si el operador es `LEAKPROOF`. `@@` (palabras) y `~*` (códigos) no lo son: la base revisaba uno por uno los fragmentos que la persona puede leer (0.5 a 1 s).

## Decisión

- **La regla de lectura como expresión, en un solo lugar de SQL.** La migración `library/0007` arma la regla una vez y la usa en la política de `document` y en la vista `library_readable_document` (`security_invoker`, así que RLS sigue aplicando). Las políticas de fragmentos y páginas usan la vista. Lo que depende solo de la persona (si está activa, sus departamentos, los que administra) va en subconsultas sin columnas de la fila: PostgreSQL las calcula una vez por consulta. Para esto se agregó `access_user_managed_departments`.
- **Sin JIT dentro de `acting_as`** (`SET LOCAL jit = off`). Fuera de una persona, el valor por defecto no cambia.
- **Funciones de búsqueda con su propio rol.** `search_lexical` y `search_codes` son `SECURITY DEFINER` y su dueño es `motor_search`: un rol **sin inicio de sesión** (`NOLOGIN`), con `BYPASSRLS` y solo `SELECT` sobre las tablas que necesitan la regla y la búsqueda. Como omiten RLS, cada función aplica la regla de forma explícita con la vista y la persona de la transacción (`app_current_user()`, la misma de RLS). Sin persona no devuelven nada. Solo devuelven ids y una puntuación, nunca texto. La aplicación vuelve a filtrar su resultado con `readable_versions_sql` (primera barrera).
- **Palabras: al menos dos, si hay de sobra.** Una pregunta larga con palabras comunes coincide con miles de fragmentos, y ordenarlos cuesta. Si la pregunta tiene dos palabras o más, primero se buscan fragmentos con al menos dos de ellas (entre las primeras diez). Si no alcanzan para el límite, el resultado es el de antes, con cualquier palabra. En una biblioteca pequeña nada cambia.
- **Memoria de vectores de pregunta.** El vector de una pregunta se guarda 24 h en la caché `query_vectors`. La llave es un hash de la persona, el modelo y el texto: el texto no se guarda, y el tiempo de respuesta no revela qué buscaron otras personas. Repetir una búsqueda no gasta cuota de la IA.

## Alternativas

- **Marcar los operadores como `LEAKPROOF`:** exige superusuario y no es cierto: un error de una expresión regular puede revelar datos.
- **Buscar con `motor_worker` o dar `BYPASSRLS` a la aplicación:** la aplicación tendría credenciales que omiten RLS. Con `motor_search` nadie puede conectarse con ese rol; solo existen dos funciones que aplican la regla.
- **Desnormalizar `department_id` en `chunk`:** no resuelve el problema de los índices. Descartada (`docs/evaluacion/fase-6.md`).
- **Índice RUM** (ordena dentro del índice): no está en Render ni en la imagen de pgvector.

## Consecuencias

- Con 100,000 fragmentos y la caché de la base caliente: **p50 258 ms y p95 336 ms**. Recién migrada (caché fría), las primeras búsquedas llegan a 1.2 s.
- La regla de lectura existe en Python (`DocumentAccessPolicy`) y en SQL (política, vista y la función anterior `library_document_readable`). Una prueba con cada combinación de membresía, visibilidad, acceso y archivo compara las cuatro.
- Las dos funciones son la única parte que omite RLS al leer contenido para la aplicación. Una prueba revisa que no devuelven nada sin persona ni a quien no puede leer, que el rol no puede iniciar sesión ni escribir y que las funciones fijan su `search_path`.
- `motor_search` se crea con superusuario, como `motor_worker`. Un volumen anterior necesita el comando de `docs/operacion/arranque.md`. En Render se resuelve junto con el rol del worker (fase 9).
- Ya no gana un fragmento con una sola palabra de la pregunta cuando hay suficientes con dos. La evaluación (`evaluar`) mide si eso cambia la calidad.
