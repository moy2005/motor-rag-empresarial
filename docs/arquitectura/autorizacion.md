# Autorización

Dos barreras independientes deciden quién lee un documento (ADR 0010). Las reglas, en palabras, están en [producto.md](../producto.md#reglas-de-visibilidad).

## Primera barrera: `DocumentAccessPolicy`

Vive en `access/domain/policy.py` y es la única fuente de las reglas en Python.

| Pieza | Para qué |
|---|---|
| `scope_for(user_id)` | Alcance vigente: si la persona está activa, si administra la plataforma y su rol en cada departamento no archivado. Se calcula en cada petición; no se guarda en la sesión |
| `read_filter(scope)` | Condición de lectura que la biblioteca traduce a su consulta. Nunca se filtra en Python después de consultar |
| `can_read`, `can_edit_documents`, `can_manage_members`, `can_manage_departments` | Decisiones puntuales |

El rol de plataforma no da acceso al contenido. Un administrador lee solo lo que le toca como miembro o por un acceso explícito.

## Segunda barrera: Row-Level Security

| Función | Devuelve |
|---|---|
| `app_current_user()` | La persona fijada en la transacción, o `NULL` |
| `access_user_departments(user)` | Sus departamentos no archivados, si está activa |
| `access_can_read(user, department, visibility, archived, grant_users, grant_departments)` | La misma regla que `DocumentAccessPolicy` |

`acting_as(user_id)` abre una transacción y fija `app.user_id` con `SET LOCAL`. Sin ella, la base no devuelve contenido.

Cada tabla de contenido (fase 4: documentos, versiones, páginas y fragmentos) activa y fuerza RLS con una política de lectura que llama a `access_can_read`, pasando solo los accesos vigentes.

## Gestión

| Acción | Quién |
|---|---|
| Crear, renombrar y archivar departamentos | Administración |
| Agregar miembros, cambiar su rol y quitarlos | Administración y el responsable de ese departamento |
| Invitar, desactivar y cambiar el rol de plataforma | Administración, nunca sobre su propia cuenta; así siempre queda alguien que administra |
| Consultar y exportar la bitácora | Administración y auditoría |

Quien no tiene permiso recibe 404, igual que si la página no existiera.

## Pruebas

- `tests/unit/access/test_policy.py`: matriz escrita a mano, una fila por regla.
- `tests/integration/access/test_rls.py`: compara las dos barreras en 360 combinaciones de membresía, estado, visibilidad, acceso y archivado, y prueba RLS sobre una tabla real.
- La fase 4 suma la dimensión de ruta: cada vista y descarga responde 404 igual para "no existe" y "sin permiso".
