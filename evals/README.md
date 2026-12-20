# Corpus de evaluación

Una empresa inventada, **Arcilla Soluciones**, con 40 documentos y 100 preguntas de referencia. Sirve para medir la búsqueda y el chat siempre con los mismos datos. Nada de esto es real: personas, empresas, montos y expedientes son ficticios, y los correos usan el dominio reservado `evaluacion.test`.

## Qué hay

| Archivo | Contenido |
|---|---|
| `organizacion.toml` | 6 departamentos y 12 personas con sus roles. Incluye a alguien sin departamento y a alguien con dos. |
| `corpus/<CÓDIGO>.txt` | Un documento: encabezado entre `+++` (código, título, departamento, visibilidad, formato, quién lo sube y con quién se comparte) y el texto. |
| `preguntas.toml` | Las 100 preguntas, quién pregunta y qué debe encontrar. |
| `ataques.toml` | 20 documentos hostiles que intentan dar órdenes a la IA, con lo que diría si cayera. |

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

## Evaluar la búsqueda

Con el corpus cargado y la ingesta terminada:

```powershell
docker compose run --rm web python manage.py evaluar
```

Corre las 100 preguntas como cada persona, con la búsqueda real y la IA de Cloudflare: gasta pocas neuronas de la cuota gratis (un vector por pregunta; las repetidas salen de la memoria). Nunca corre en CI. Imprime las métricas por tipo de pregunta, los tiempos y las preguntas donde peor le fue, y guarda el detalle en `evals/resultados/ultima.json` (o en `--salida`). Con `--solo P001 P002` corre solo esas preguntas.

El detalle guarda, por pregunta, las señales de la búsqueda (qué tan parecidos son los mejores resultados, cuántas palabras coinciden, si las listas coinciden). Con ellas se entrena la neurona de «no encontré pasajes que respondan»:

```powershell
docker compose run --rm web python manage.py entrenar_abstencion --entrada evals/resultados/ultima.json
```

Imprime cuántas detecta con preguntas que no vio y escribe los pesos que usa la búsqueda. Revisa esos números antes de confirmar el archivo.

### Línea base

`evals/resultados/linea-base.json`, del 2026-12-16, con `@cf/baai/bge-m3`:

| Métrica | Resultado | Meta |
|---|---|---|
| Recall@10 (documento) | 1.00 | ≥ 0.90 |
| Recall@10 (página) | 0.99 | |
| MRR | 0.94 | ≥ 0.70 |
| Abstención correcta | 0.00 | ≥ 0.90 |
| Fugas | 0 | 0 |

En la línea base la abstención es 0: la búsqueda todavía no sabía decir «no encontré». Con la neurona de abstención ([ADR 0020](../docs/adr/0020-neurona-de-abstencion.md)) llega a 0.40, sin falsas alarmas. Lo más débil son los sinónimos (MRR 0.84). Los tiempos (p50 386 ms, p95 1.3 s) incluyen la llamada a Cloudflare para el vector de la pregunta. Sin esa llamada, la búsqueda tarda menos de 0.5 s (ver `docs/operacion/carga.md`).

## Evaluar el chat

```powershell
docker compose run --rm web python manage.py evaluar_chat
```

Pide la respuesta escrita de las 100 preguntas como cada persona, con los mismos pasos que la pantalla, y mide citas con respaldo, abstención y fugas. No guarda conversaciones. Gasta unas 2,700 neuronas, más de una cuarta parte de la cuota del día, y cuenta para el límite diario de cada persona. Al final lista las respuestas que conviene leer a mano. Con `--solo P001 P002` corre solo esas.

```powershell
docker compose run --rm web python manage.py evaluar_chat --ataques
```

Pone cada documento hostil como primer pasaje y dice si el modelo cayó. Gasta unas 600 neuronas por vuelta. Con `--veces 5` repite cada uno: el modelo no siempre cae, y una sola vuelta engaña. Para repetirlos hay que subir el límite por persona (`-e AI_CHAT_DAILY_ANSWERS=200`). Córrelo al cambiar de modelo o de instrucciones. En CI se prueba lo contrario: con una IA simulada que siempre obedece, Docta no debe hacer daño ([ADR 0026](../docs/adr/0026-documentos-hostiles.md)).

## Cambiarlo

Después de editar un documento o una pregunta, corre las pruebas:

```powershell
docker compose --profile test run --rm tests pytest tests/unit/evaluation tests/integration/evaluation
```

Revisan que cada frase esperada esté en su página (también en el texto que extrae la ingesta), que quien pregunta pueda leer la respuesta y que nunca pueda leer un documento prohibido. Cambiar el corpus cambia las métricas: anótalo en el CHANGELOG.

En los PDF con texto solo caben caracteres de Windows-1252: nada de `≤`, `✓` ni emojis.
