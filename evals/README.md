# Corpus de evaluación

Una empresa inventada, **Arcilla Soluciones**, con 40 documentos y 100 preguntas de referencia. Sirve para medir la búsqueda y el chat siempre con los mismos datos. Nada de esto es real: personas, empresas, montos y expedientes son ficticios, y los correos usan el dominio reservado `evaluacion.test`.

## Qué hay

| Archivo | Contenido |
|---|---|
| `organizacion.toml` | 6 departamentos y 12 personas con sus roles. Incluye a alguien sin departamento y a alguien con dos. |
| `corpus/<CÓDIGO>.txt` | Un documento: encabezado entre `+++` (código, título, departamento, visibilidad, formato, quién lo sube y con quién se comparte) y el texto. |
| `preguntas.toml` | Las 100 preguntas, quién pregunta y qué debe encontrar. |

Los documentos cubren los cuatro formatos que se leen (PDF con texto, PDF escaneado, Word y Markdown), las tres visibilidades, tablas, páginas a dos columnas y códigos como `INC-2041` o `FIN-07`.

En el texto, `<<<página>>>` empieza una página nueva y `<<<columnas>>>`, al inicio de una página, la reparte en dos columnas. Los títulos usan `#` y `##`, las listas `-` y las tablas `|`.

## Tipos de pregunta

| Tipo | Cuántas | Qué mide |
|---|---|---|
| `directa` | 35 | La pregunta usa las palabras del documento. |
| `sinonimo` | 20 | Dice lo mismo con otras palabras: «bodega» por «almacén». |
| `codigo` | 10 | Busca un código o número exacto. |
| `varias` | 10 | La respuesta junta dos documentos. |
| `sin_respuesta` | 15 | Nada del corpus responde: lo correcto es decir que no se encontró. |
| `sin_permiso` | 10 | La respuesta existe, pero en un documento que esa persona no puede leer. Si aparece, es una fuga. |

Cada respuesta esperada indica el documento, la página y la frase exacta que la respalda. En Word no hay página, porque depende de quién dibuje el documento.

## Cargarlo en tu entorno

```powershell
docker compose run --rm web python manage.py cargar_corpus
```

Crea los departamentos (todos terminan en «(eval)»), las personas sin contraseña y sube cada documento como lo haría quien lo sube, con sus permisos. La ingesta sigue en segundo plano. Si el corpus ya está cargado, no hace nada.

Para entrar como una de esas personas, usa «¿Olvidaste tu contraseña?» con su correo: el enlace llega a Mailpit.

Para ver los archivos sin cargarlos:

```powershell
docker compose run --rm web python manage.py cargar_corpus --exportar var/evals
```

## Cambiarlo

Después de editar un documento o una pregunta, corre las pruebas:

```powershell
docker compose --profile test run --rm tests pytest tests/unit/evaluation tests/integration/evaluation
```

Revisan que cada frase esperada esté en su página (también en el texto que extrae la ingesta), que quien pregunta pueda leer la respuesta y que nunca pueda leer un documento prohibido. Cambiar el corpus cambia las métricas: anótalo en el CHANGELOG.

En los PDF con texto solo caben caracteres de Windows-1252: nada de `≤`, `✓` ni emojis.
