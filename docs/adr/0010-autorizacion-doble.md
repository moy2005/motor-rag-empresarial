# 0010. Autorización en dos barreras

**Estado:** aceptada · **Fecha:** 2026-12-14

## Contexto

Una sola consulta sin filtro bastaría para filtrar un documento.

## Decisión

`DocumentAccessPolicy` en la aplicación y Row-Level Security en PostgreSQL. La aplicación se conecta con un rol que no es dueño de las tablas ni tiene `BYPASSRLS`; el usuario se fija con `SET LOCAL` en cada transacción.

## Alternativas

- **Solo la aplicación:** un descuido expone datos.
- **Solo RLS:** difícil de explicar en la interfaz y de probar por caso de uso.

## Consecuencias

- Sin usuario fijado, la base no devuelve nada.
- Migraciones y workers usan roles distintos.
- En Neon, el rol de la aplicación se crea por SQL, porque los creados desde su consola pueden omitir RLS.
- Hay que medir el efecto en la búsqueda (fase 6).
