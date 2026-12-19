# Autorización

Dos barreras independientes deciden quién lee un documento (ADR 0010). Las reglas, en palabras, están en [producto.md](../producto.md#reglas-de-visibilidad).

## Primera barrera: `DocumentAccessPolicy`

Vive en `access/domain/policy.py` y es la única fuente de las reglas en Python.

| Pieza | Para qué |
|---|---|
| `scope_for(user_id)` | Alcance vigente: si la persona está activa, si administra la plataforma y su rol en cada departamento no archivado. Se calcula en cada petición; no se guarda en la sesión |
| `read_filter(scope)` | Condición de lectura que la biblioteca traduce a su consulta. Nunca se filtra en Python después de consultar |
| `list_filter(scope)` | Qué aparece en la biblioteca: lo legible más los documentos de los departamentos donde la persona es editora o responsable. Ver un título no da lectura del contenido |
| `can_read`, `can_edit_documents`, `can_manage_access`, `can_manage_members`, `can_manage_departments` | Decisiones puntuales. `can_manage_access` (visibilidad, accesos, archivado y purga) es solo del responsable |

El rol de plataforma no da acceso al contenido. Un administrador lee solo lo que le toca como miembro o por un acceso explícito.

## Segunda barrera: Row-Level Security

| Función | Devuelve |
|---|---|
| `app_current_user()` | La persona fijada en la transacción, o `NULL` |
| `access_user_departments(user)` | Sus departamentos no archivados, si está activa |
| `access_can_read(user, department, visibility, archived, grant_users, grant_departments)` | La misma regla que `DocumentAccessPolicy` |

`acting_as(user_id)` abre una transacción y fija `app.user_id` con `SET LOCAL`. Sin ella, la base no devuelve contenido.

Cada tabla de contenido activa y fuerza RLS. Desde la fase 4:

| Tabla | Ver | Crear, cambiar o borrar |
|---|---|---|
| `document` | `library_document_readable(...)` (llama a `access_can_read` con los accesos vigentes) o `access_can_manage_documents` | `access_can_manage_documents(persona, departamento)`: editor o responsable |
| `document_version` | Si se ve su documento | Si se administra su documento |
| `document_grant` | Siempre (las reglas de lectura lo consultan) | `access_can_manage_access`: solo el responsable. Quien sube un documento restringido recibe su propio acceso |
| `document_tag` | Si se ve su documento | Editor o responsable |
| `page` | `library_document_readable` del documento: administrar no da lectura | Nadie desde la web; solo el worker |
| `chunk` | `library_document_readable` del documento, como `page` | Nadie desde la web; solo el worker |
| `chunk_region` | Si se ve su fragmento | Nadie desde la web; solo el worker |
| `chunk_embedding` | Si se ve su fragmento | Nadie desde la web; solo el worker |
| `ingestion_job` | Si se ve su versión | Crear: quien sube la versión (editor o responsable), a su nombre. Avanzar: solo el worker |
| `conversation`, `message` | Solo quien empezó la conversación | Solo quien empezó la conversación |
| `citation` | Si se ve su mensaje | Crear: en un mensaje propio y solo hacia un fragmento que la persona puede leer en ese momento. Nadie la cambia. Si se borra la versión, la base la deja sin fragmento (ADR 0021) |
| `generation_run` | Si se ve su mensaje | Si se ve su mensaje |
| `feedback`, `retrieval_run` | Si se ve su mensaje | Solo en una respuesta propia |
| `message_department` | Si se ve su mensaje | Solo en una pregunta propia |
| `search_feedback` | Solo quien votó | Solo quien votó |

La descarga pregunta a las dos barreras por separado antes de abrir el archivo: `can_read` en Python y `library_document_readable` en la base. Si cualquiera dice que no, responde 404 y no queda registro de descarga. El archivo sale siempre como adjunto, con `Content-Security-Policy: sandbox` y sin caché, para que el navegador no lo interprete dentro de la aplicación.

La imagen de una página (`/paginas/<versión>/<n>.png`) revisa las dos barreras en cada petición, aunque ya esté guardada, y solo existe para la versión vigente. Sin permiso responde el mismo 404 que una página inexistente y nunca queda en caché ([ADR 0022](../adr/0022-visor-de-pagina.md)).

Elegir departamentos al preguntar solo limita: se suma a la regla de lectura en el mismo SQL. Marcar un departamento ajeno no muestra nada nuevo ([ADR 0025](../adr/0025-opiniones-y-alcance.md)).

La respuesta escrita usa una búsqueda nueva con los permisos del momento. Si la persona pierde una fuente mientras se escribe, la base rechaza la cita y la respuesta se descarta. El modelo nunca recibe respuestas anteriores ([ADR 0023](../adr/0023-respuesta-escrita.md)).

Páginas, fragmentos, sus zonas y sus vectores se leen solo con `library_document_readable`: administrar no da lectura del contenido.

El worker de ingesta usa su propio rol, `motor_worker`, que omite RLS y solo tiene los permisos que le dan las migraciones, tabla por tabla. Entra con `SET LOCAL ROLE` dentro de su transacción; la aplicación web no es miembro de ese rol y la base le negaría el cambio ([ADR 0015](../adr/0015-ingesta-y-rol-del-worker.md)). `ai_call` tampoco tiene RLS: son números sin contenido, y la aplicación necesita sumar los de todos para cuidar la cuota. `file_blob` y `tag` no tienen RLS: no son contenido y no salen de la aplicación sin pasar por un documento.

## Gestión

| Acción | Quién |
|---|---|
| Crear, renombrar y archivar departamentos | Administración |
| Agregar miembros, cambiar su rol y quitarlos | Administración y el responsable de ese departamento |
| Invitar, desactivar y cambiar el rol de plataforma | Administración, nunca sobre su propia cuenta; así siempre queda alguien que administra |
| Consultar y exportar la bitácora | Administración y auditoría |
| Subir versiones, cambiar título y etiquetas de un documento | Editor y responsable de su departamento |
| Cambiar la visibilidad, compartir con vencimiento, archivar, restaurar y eliminar para siempre | Solo el responsable de su departamento. La administración de la plataforma no administra contenido |
| Archivar o restaurar varios documentos a la vez | Igual que la acción individual: cada documento se revisa por separado y los que la persona no administra se omiten |
| Descargar cualquier versión | Quien puede leer el documento. Administrarlo no basta |

Quien no tiene permiso recibe 404, igual que si la página no existiera.

## Pruebas

- `tests/unit/access/test_policy.py`: matriz escrita a mano, una fila por regla.
- `tests/integration/access/test_rls.py`: compara las dos barreras en 360 combinaciones de membresía, estado, visibilidad, acceso y archivado, y prueba RLS sobre una tabla real.
- La fase 4 suma la dimensión de ruta: cada vista y descarga responde 404 igual para "no existe" y "sin permiso".
