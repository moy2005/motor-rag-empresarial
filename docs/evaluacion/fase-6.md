# Informe de la fase 6: búsqueda

Fecha: 2026-12-17. Corpus de evaluación: 40 documentos y 100 preguntas (`evals/`). Todas las mediciones con Cloudflare Workers AI en el plan gratuito (10,000 neuronas al día).

## Resultado

| Métrica | Resultado | Meta | Estado |
|---|---|---|---|
| Recall@10 (documento) | 1.00 | ≥ 0.90 | Cumple |
| Recall@10 (página) | 0.99 | | |
| MRR | 0.94 | ≥ 0.70 | Cumple |
| Fugas | 0 | 0 | Cumple |
| Búsqueda por código exacto | MRR 0.95 | | Funciona |
| p95 con 100,000 fragmentos | 336 ms | < 500 ms | Cumple |
| Abstención correcta en la búsqueda | 0.40, sin falsas alarmas | ≥ 0.90 | Ajustada: se mide en el chat (fase 7) |

## Comparaciones

### Reranker (`bge-reranker-base`, los 10 mejores)

| | Sin reranker | Con reranker |
|---|---|---|
| MRR total | **0.94** | 0.90 |
| Directas | 0.97 | 0.99 |
| Sinónimos | **0.84** | 0.70 |
| Códigos | 0.95 | 1.00 |
| Varias fuentes | **1.00** | 0.90 |
| Tiempo extra | | 340 ms (p95 525 ms) |
| Cuota | | ~1 neurona por búsqueda |

**Decisión: no se usa.** Ordena peor las preguntas con sinónimos: entiende mal el español cuando la pregunta usa otras palabras que el documento. Su puntuación tampoco sirve sola para la abstención: da casi 0 a sinónimos que sí tienen respuesta.

### Modelos de vectores (solo búsqueda por significado)

| Modelo | MRR | Recall@10 | Sinónimos | Neuronas por millón de tokens |
|---|---|---|---|---|
| `bge-m3` (actual) | **0.91** | 0.95 | 0.79 | 1,075 |
| `qwen3-embedding-0.6b` | 0.90 | 0.99 | 0.81 | 1,075 |
| `embeddinggemma-300m` | 0.87 | 0.97 | 0.75 | 154 |

**Decisión: se queda `bge-m3`.** Ninguno es claramente mejor; cambiar obliga a vectorizar todo de nuevo. `embeddinggemma` es 7 veces más barato, pero ordena peor y tiene 768 dimensiones (otra columna). Vectorizar el corpus entero (152 fragmentos) cuesta menos de 100 neuronas con cualquiera.

### Abstención

Ver [ADR 0020](../adr/0020-neurona-de-abstencion.md). Validación dejando una fuera:

| Opción | AUC | Detecta (de 25) | Falsas alarmas (de 75) |
|---|---|---|---|
| Umbral sobre el parecido | 0.85 | 9 | 3 |
| **Neurona con 3 señales** | **0.88** | **10** | **0** |
| Neurona con 7 señales | 0.86 | 10 | 2 |
| Neurona + reranker | | 13 | 2 |

### Modelo del chat

| Modelo | Resultado |
|---|---|
| `gpt-oss-20b` | 9 de 9 bien: 6 respuestas con cita y 3 abstenciones correctas. Unas 20 neuronas por pregunta con 5 pasajes (~500 preguntas al día gratis) y ~1 s |
| `qwen3-30b-a3b-fp8` | Retirado por Cloudflare el 20/11/2026 |
| `glm-5.3-flash` | Solo en el plan de pago |

**Decisión: se confirma `gpt-oss-20b`** ([ADR 0011](../adr/0011-ia-cloudflare.md)). Necesita `max_tokens` de al menos 1024: su razonamiento usa el mismo espacio y, con 256, cortó 3 de 9 respuestas. Razonamiento en «low».

### `department_id` en `chunk`

**Decisión: no se agrega.** La búsqueda ya cumple los 500 ms sin esa columna ([ADR 0019](../adr/0019-velocidad-de-busqueda.md)): el permiso se calcula una vez por consulta, no por fragmento, así que acortar la cadena de políticas casi no ahorra. Una desnormalización obligaría a mantenerla al mover un documento de departamento. Se revisa si la medición empeora.

## Gasto de cuota de esta fase

| Qué | Neuronas |
|---|---|
| Vectorizar el corpus (152 fragmentos) | ~80 |
| Una evaluación completa (100 preguntas) | ~3 |
| Prueba del reranker | 99 |
| Comparar 3 modelos de vectores | ~250 |
| Prueba del chat (12 respuestas) | ~240 |

Todo cupo en el plan gratuito.

## Revisión de seguridad

- **Funciones `SECURITY DEFINER`** (`search_lexical`, `search_codes`): fijan `search_path`, no arman SQL con texto, no devuelven contenido y aplican la regla de lectura con la persona de la transacción. Sin persona no devuelven nada. Solo `motor_app` y `motor_migrator` pueden ejecutarlas. Su dueño, `motor_search`, no puede iniciar sesión ni escribir. Lo prueban `test_search_functions.py` y `test_reading_rls.py`.
- **Políticas nuevas:** la misma regla que `DocumentAccessPolicy`, comparada en cada combinación de membresía, visibilidad, acceso compartido y archivo.
- **Memoria de vectores:** por persona y solo con el hash; el texto de la pregunta no se guarda.
- **Pesos de la neurona:** un archivo del repositorio, validado al cargarlo (números finitos, señales conocidas, umbral entre 0 y 1). No vienen de las personas usuarias.
- **Reportes de evaluación:** datos ficticios; solo la línea base entra al repositorio.
- **Adaptador de Cloudflare:** un corte de conexión ya no tumba la búsqueda; sigue por palabras. Los errores nunca incluyen el token.
- gitleaks: solo las 3 falsas alarmas conocidas.
