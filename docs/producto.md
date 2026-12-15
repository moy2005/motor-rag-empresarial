# Producto

## Glosario

El código usa el término en inglés; la interfaz, el término en español.

| Término | Código | Significado |
|---|---|---|
| Departamento | `Department` | Grupo que posee documentos y tiene miembros |
| Membresía | `Membership` | Relación entre una persona y un departamento, con un rol |
| Documento | `Document` | Entidad con título, dueño y visibilidad. No es el archivo |
| Versión | `DocumentVersion` | Archivo concreto de un documento. Solo una está activa |
| Visibilidad | `visibility` | Organización, departamento o restringida |
| Acceso | `DocumentGrant` | Permiso explícito a una persona o departamento, con vencimiento opcional |
| Fragmento | `Chunk` | Parte de una versión que se busca y se cita |
| Región | `ChunkRegion` | Zona de la página donde está el fragmento |
| Alcance | `AccessScope` | Conjunto de documentos que una persona puede leer en este momento |
| Evidencia | `Evidence` | Fragmentos enviados al modelo para responder |
| Cita | `Citation` | Enlace entre una afirmación y su fragmento |
| Abstención | `Abstention` | Respuesta que declara que no hay evidencia suficiente |
| Trabajo | `IngestionJob` | Procesamiento de una versión |

## Reglas de visibilidad

| Visibilidad | Quién puede leer |
|---|---|
| Organización | Toda persona activa |
| Departamento | Miembros del departamento dueño, más accesos explícitos |
| Restringida | Solo accesos explícitos. Ni siquiera los demás miembros del departamento |

- Al crear un documento restringido se concede acceso a quien lo crea.
- Editor y responsable administran los documentos de su departamento. En los restringidos necesitan además un acceso explícito para **leer** el contenido; el responsable puede concederlo, y eso queda auditado.
- Administrador y auditor no leen contenido por su rol.
- Un documento archivado no aparece en búsquedas ni respuestas.
- Desactivar a una persona corta sus sesiones y accesos de inmediato.

## Historias de usuario

### Lector

1. Como lector pregunto en lenguaje natural y recibo una respuesta con citas.
   - Cada cita abre la página correcta con el pasaje resaltado.
   - Sin evidencia suficiente, el sistema lo dice y no inventa.
2. Como lector limito una pregunta a ciertos documentos o departamentos.
   - Solo puedo elegir entre los que tengo permitidos.
3. Como lector busco un código exacto, como `MX-409`, y encuentro el documento que lo contiene.
4. Como lector retomo una conversación anterior.
   - Si perdí acceso a una fuente, esa respuesta se oculta completa.
5. Como lector marco una respuesta como útil o incorrecta e indico el motivo.

### Editor

6. Como editor subo varios archivos y veo su progreso.
   - Un fallo en uno no detiene a los demás, y el mensaje explica cómo corregirlo.
7. Como editor subo una versión nueva.
   - La anterior sigue respondiendo hasta que la nueva está lista.
8. Como editor reintento un procesamiento desde la etapa que falló.

### Responsable

9. Como responsable agrego miembros y les asigno rol.
10. Como responsable comparto un documento con otra persona o departamento hasta una fecha.
    - Al vencer, deja de aparecer sin intervención de nadie.
11. Como responsable veo qué preguntas quedaron sin respuesta, para saber qué documentación falta.
    - Veo el tema y el conteo, no quién preguntó.

### Administrador

12. Como administrador invito personas y creo departamentos.
13. Como administrador cambio el modelo de IA sin interrumpir el servicio.

### Auditor

14. Como auditor consulto quién vio, subió, compartió o eliminó un documento, y lo exporto.

## Fuera de la versión 1

Varias empresas en una instalación, SSO, app móvil nativa, conectores externos, edición de documentos y agentes que ejecuten acciones.
