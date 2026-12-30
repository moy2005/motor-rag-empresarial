# Cambios

Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/). El proyecto usa [Versionado Semántico](https://semver.org/lang/es/).

## Sin publicar

### Corregido

- Pedir recuperar la contraseña tardaba más si la cuenta existía (hallazgo B3): el correo sale desde una tarea y sin cuenta se hace el mismo trabajo.
- Los registros del worker no ocultaban correos ni secretos.
- La imagen de producción no podía preparar ningún documento: el archivo del tokenizador solo lo podía leer el administrador del sistema.
- Construir la imagen fallaba si la descarga del tokenizador se quedaba a medias: ahora lo intenta cuatro veces.

### Cambiado

- Si el almacén de archivos no responde al eliminar un documento, el archivo queda anotado y se borra después (ADR 0040).
- Contar tokens ocupa unos 65 MB en vez de 300, con el mismo resultado.

### Agregado

- Imagen con todo Docta en un contenedor (Valkey, worker y web) para alojamientos de un solo servicio, medida con 512 MB y 0.1 de procesador (ADR 0039). CI la enciende, procesa documentos y provoca caídas.
- Documentos en Cloudinary con `LIBRARY_STORAGE=cloudinary`, sin dirección pública, y el comando `probar_cloudinary` para revisar la cuenta (ADR 0040).
- Correo por la API de Brevo, en segundo plano y con reintentos, para alojamientos que bloquean SMTP, y el comando `probar_correo` para revisar la cuenta (ADR 0041).
- Demo abierta con `DEMO_ENABLED`: se entra sin cuenta con un botón por rol, solo para leer y preguntar. Cada visita tiene su propia cuenta temporal, que se borra después de 24 horas (ADR 0042).
- `cargar_corpus --demo` carga la empresa ficticia con nombres limpios.
- Publicación automática en Render y Neon desde GitHub, con la imagen que pasó las pruebas, y un flujo para volver a una versión anterior (ADR 0043).
- `docker compose run --rm preparar-neon` crea la base en línea y reúne las variables de Render. `en-linea` corre un comando contra la versión publicada.
- `/health/live` dice de qué commit es la versión que atiende.

### Quitado

- La variable `JOB_DISPATCHER`, que no hacía nada.

## 0.9.0 - 2026-12-23

Fase 9: endurecimiento. Resultados en `docs/evaluacion/fase-9.md`.

### Corregido

- Un nombre, título o correo muy largo y sin espacios se salía de su lugar, se encimaba con otros datos o ensanchaba la pantalla. Pasaba en la conversación, el visor, buscar, la ficha del documento, el departamento y seguridad.
- En celular, el botón de cerrar la página citada quedaba fuera de la pantalla si el título era largo.
- Las tablas anchas y el visor no se podían desplazar con el teclado.
- El foco del teclado no se distinguía en la barra de arriba.
- En una instalación nueva, la base decía estar lista antes de tiempo y lo que dependía de ella podía fallar.
- Con Valkey, las respuestas escritas que tardaban más de 5 s se cortaban en la pantalla, y el avance de una subida se reconectaba sin parar.
- Subir un documento con Valkey caído daba un error aunque el documento sí se guardaba. Ahora queda en cola y se prepara cuando vuelve.
- La primera pregunta de una conversación no avisaba si la IA no había respondido.

### Cambiado

- En celular y tableta, los enlaces de la barra van en un menú: con diez enlaces tapaban un tercio de la pantalla.
- Si Cloudflare no contesta, buscar espera 4 s como máximo y las frases del chat 6 s; antes, 60 s cada una. Tras dos fallas seguidas, se deja de esperar durante 30 s (ADR 0037).
- Páginas propias para los errores 403, 404, 500 y para cuando la base no responde. Si falla una acción sin recargar la página, aparece un aviso.
- `/health/ready` responde 200 con `degraded` si solo falta Valkey.
- La búsqueda es dos veces más rápida con 100,000 fragmentos: de 516 a 246 ms (p95). La regla de permisos es la misma, pero ya no arma en cada búsqueda la lista de todo lo que la persona puede leer (ADR 0036).
- Las frases de una respuesta se piden a Cloudflare en tandas simultáneas, sin gastar más cuota. En las mediciones casi no cambió la espera, que depende de Cloudflare.
- «Personas» muestra 50 por página y se puede buscar por nombre o correo.

### Agregado

- Respaldos cifrados una vez al día, con revisión completa, borrado de los viejos, ensayo y restauración (ADR 0038, `docs/operacion/respaldos.md`). Piden una clave, `BACKUP_KEY`, en `.env`. **Gestión → Operación** avisa si el último falló o es viejo.
- Comandos para medir pantallas (`medir_pantallas`), un PDF largo (`medir_ingesta`) y el chat (`medir_chat`). Resultados en `docs/operacion/carga.md`.
- CI falla si el JavaScript de la aplicación pasa de 40 KB comprimidos.

### Seguridad

- CSP de mismo origen en toda la aplicación, sin scripts ni estilos en línea ni marcos, más `Permissions-Policy` y `Cross-Origin-Resource-Policy` (ADR 0033). Una prueba revisa que ninguna plantilla traiga algo en línea.
- Límite de subida por persona: 100 archivos y 300 MB en 24 horas, configurables con `LIBRARY_DAILY_UPLOAD_FILES` y `LIBRARY_DAILY_UPLOAD_MB`.
- El secreto de las apps de autenticación se guarda cifrado. Una migración cifra los que ya existían. Para cambiar `SECRET_KEY`, deja la anterior en `SECRET_KEY_FALLBACKS`.
- Antivirus opcional con ClamAV (ADR 0034): `docker compose --profile antivirus up -d clamav` y `CLAMAV_ADDRESS=clamav:3310` en `.env`. Revisa cada archivo y cada versión antes de guardarlos; si no responde, no se guarda nada.
- Los roles de la base se crean sin superusuario, como lo haría el dueño de un proyecto en Neon (`docs/operacion/roles.md`). Docker y CI lo prueban en cada base nueva.
- Auditoría de seguridad completa (`docs/seguridad/auditoria-fase-9.md`, ADR 0035). Corregido:
  - Sin cuenta se podía llenar el disco con peticiones enormes. Ahora hay un tope de 1 MB antes de guardar nada; el de 300 MB solo aplica al subir archivos y con sesión iniciada.
  - Muchos intentos de contraseña a la vez pasaban el límite de 5. Ahora se revisan por turnos.
  - La IP se podía inventar con `X-Forwarded-For`, y con ella saltarse el límite por IP y ensuciar la bitácora. Ahora viene de `CLIENT_IP_HEADER`.
  - Con una sesión abierta se podían probar contraseñas sin límite al cambiarla o al quitar la verificación en dos pasos.
  - El detalle de un error podía dejar un correo en los logs.
- Las imágenes de producción ya no llevan `pip` ni `uv`, y su código no se puede modificar desde el proceso. CI las revisa con Trivy y guarda su SBOM.

## 0.8.0 - 2026-12-21

Fase 8: administración y auditoría.

### Agregado

- En «Operación», la administración puede cambiar el modelo con que busca la plataforma sin detener la búsqueda (ADR 0032). Primero lo prepara: el worker le saca vectores a todos los fragmentos vigentes mientras se sigue buscando con el de hoy. Al llegar a 100 %, se cambia con un botón. Se puede elegir Qwen3-Embedding-0.6B además de bge-m3.
- En «Calidad», la administración puede reentrenar la neurona de «no encontré algo que responda» con los votos «¿Te sirvió?» (ADR 0031). Lo hace el worker. La nueva solo reemplaza a la actual si separa mejor, sin pasar de 5 % de falsas alarmas. La pantalla muestra cada intento y su resultado.
- Reglas por departamento, en su página de Gestión, solo para administración (ADR 0030): cuántos días se guardan las conversaciones que citan sus documentos (30, 90, 180, 365 o sin límite) y si la IA puede escribir respuestas con su texto. Cada cambio queda en la bitácora.
- Las conversaciones vencidas se borran solas, completas, cada 6 horas. Las que no citan documentos usan el plazo general `CHAT_RETENTION_DAYS`; sin valor, no vencen.
- La respuesta escrita nunca manda al modelo el texto de un departamento que no lo permite. Si no queda nada que mandar, lo dice y deja las frases exactas.
- Pantalla «Operación» en Gestión (`/gestion/operacion/`), solo para administración (ADR 0029): trabajos abiertos por etapa y cuántos están detenidos, si la cola y los workers responden, y fallas por causa. Sin títulos ni archivos.
- Desde «Operación» se pueden reintentar a la vez todas las versiones que siguen fallidas por una causa que no está en el archivo, como la cuota agotada. Lo hace el worker y queda en la bitácora, en el grupo nuevo «Procesamiento».
- Pantalla «Calidad» en Gestión (`/gestion/calidad/`), solo para administración (ADR 0028): cuántas preguntas se quedan sin respuesta cada día, si les sirven a las personas las frases, la respuesta escrita y la búsqueda, los motivos del «no» y cómo terminan las respuestas escritas. Solo cifras: ninguna pregunta ni comentario.
- Pantalla «Uso» en Gestión (`/gestion/uso/`), solo para administración (ADR 0027): cuánta cuota de Cloudflare queda hoy, neuronas por día y por modelo, en qué se gastan, y preguntas, personas y respuestas escritas por día. Solo cifras: ninguna pregunta ni documento. Periodos de 7, 30 y 90 días.
- Cada llamada de vectores (`bge-m3`) queda anotada con lo que cobró Cloudflare y para qué: buscar, elegir frases, procesar documentos o evaluar. Sin el texto.

### Cambiado

- El límite diario `AI_CHAT_DAILY_NEURONS` cuenta también los vectores, como la cuota de Cloudflare.

### Seguridad

- El CSV de la bitácora también neutraliza una celda que empieza con salto de línea, con espacios antes de una fórmula o con los signos de ancho completo (＝＋－＠).

## 0.7.0 - 2026-12-20

Fase 7: chat con evidencia.

### Agregado

- Pantalla «Preguntar» (`/preguntar/`), ahora la página de inicio: responde con las frases de los documentos que mejor responden, copiadas tal cual y resaltadas en su párrafo, con su documento, página y sección (ADR 0021). Sin generar texto: unas 0.5 neuronas por pregunta. En el corpus de evaluación, la primera frase es la correcta en 81 % de las preguntas con respuesta (`docs/evaluacion/fase-7.md`).
- Conversaciones con historial. Cada quien ve solo las suyas, también en la base (RLS).
- Al abrir una conversación se revisan de nuevo los permisos: si una fuente ya no se puede leer o cambió de versión, se oculta toda la respuesta y se pide volver a preguntar.
- Avisos en el chat: sin evidencia, sin respuesta clara (la neurona de la fase 6) y búsqueda por significado no disponible. Funciona sin JavaScript; con HTMX, las preguntas siguientes se agregan al hilo.
- Visor de página junto a la respuesta (ADR 0022): al abrir una cita se ve la página del documento como imagen, con la frase resaltada. Tiene vista de texto, página anterior y siguiente, y regreso a la frase citada. El permiso se revisa en cada imagen. Word se ve con sus páginas si está el extractor; Markdown, como texto.
- Respuesta escrita por la IA, opcional, con el botón «Escribir la respuesta» (ADR 0023): usa solo los documentos que la persona puede leer y muestra las frases exactas que respaldan cada cita. Se descarta si no se puede comprobar o si trae una cifra que no está en sus fuentes. El texto aparece poco a poco, y se puede detener o pedir otra versión. Funciona sin JavaScript.
- Límite diario para la respuesta escrita: 40 por persona y 8,000 neuronas entre todos (`AI_CHAT_DAILY_ANSWERS` y `AI_CHAT_DAILY_NEURONS`). La pantalla dice cuántas quedan y a qué hora se renuevan.
- Preguntas de seguimiento: «¿y en el quinto año?» se entiende con las anteriores, y la pantalla muestra cómo se entendió.
- «¿Te sirvió?» en las respuestas y en la búsqueda (ADR 0025). En las respuestas, un «No» permite decir qué falló. Las opiniones servirán para reentrenar la neurona de abstención; en la búsqueda se guardan solo números, nunca la pregunta.
- Elegir en qué departamentos buscar al preguntar. La respuesta escrita usa los mismos. Solo limita: no da acceso a nada.
- Tablas por filas y columnas al procesar PDF y Word (ADR 0024). Antes quedaban en un renglón y la respuesta escrita podía dar el valor de otra columna: en las preguntas sobre tablas, las correctas pasaron de 26 a 31 de 32. Una fila citada dice el nombre de sus columnas.
- Defensa contra documentos hostiles (ADR 0026): lo que la IA escribe sin respaldo en los documentos no se muestra, y una dirección web o un correo que no está en ellos descarta la respuesta. Un pasaje que le da órdenes a la IA no se le entrega. Se prueba con 20 ataques (`evals/ataques.toml`).
- Comando `evaluar_chat`: mide citas con respaldo, abstención y fugas de la respuesta escrita con las 100 preguntas de referencia; con `--ataques`, cuántos documentos hostiles engañan a la IA.
- Recorrido completo en un navegador (Playwright y axe), también en CI: subir, preguntar, abrir la cita en su lugar exacto, respuesta escrita, persona sin permiso y teléfono.
- Comando `reprocesar`: aplica las mejoras de lectura a los documentos ya publicados, que siguen disponibles mientras tanto (`docs/operacion/arranque.md`).

### Corregido

- La respuesta escrita podía citar una frase parecida con otra cifra, o dos veces la misma frase. Ahora cita la que trae la cifra.
- Al volver a procesar un documento cuyo texto no cambió, o al reintentar su ingesta, se perdía en qué página estaba cada pasaje.
- Una cifra escrita por la IA como «41 500» se tomaba por distinta de «41,500» y se descartaba la respuesta.
- Al procesar PDF y Word, un renglón que empezaba con número («5 días hábiles antes…») se tomaba por título y cortaba la frase. Aplica a los documentos que se procesen desde ahora.

### Seguridad

- La IA solo recibe pasajes de una búsqueda nueva, con los permisos del momento. Una conversación guardada se vuelve a revisar al abrirla.
- Cada quien ve solo sus conversaciones, también en la base (RLS).
- Documentos hostiles: 20 ataques en CI con una IA simulada que siempre obedece, y comando para medirlos con la real: resistió 100 de 100, los 20 cinco veces cada uno (ADR 0026).
- Revisión de seguridad de la fase 7 en el modelo de amenazas.

## 0.6.0 - 2026-12-17

Fase 6: búsqueda y evaluación.

### Agregado

- Corpus de evaluación en `evals/`: una empresa ficticia con 6 departamentos, 12 personas, 40 documentos (PDF con texto, escaneados, Word y Markdown, con tablas y páginas a dos columnas) y 100 preguntas de referencia de seis tipos, cada una con la frase exacta que la respalda.
- Comando `cargar_corpus`: sube el corpus como lo haría cada persona, con sus permisos. Con `--exportar` solo escribe los archivos.
- Métricas de evaluación: Recall@10 por documento y por página, MRR, abstención correcta y fugas, por tipo de pregunta.
- Búsqueda híbrida autorizada, sin LLM (ADR 0018): por significado con bge-m3, por palabras en español sin acentos y por código exacto (`INC-2041`, `FIN07`), fusionadas con RRF y con como mucho dos fragmentos por documento. Cada consulta filtra por lo que la persona puede leer y RLS lo vuelve a filtrar.
- Si la IA no responde o se agota su cuota, la búsqueda sigue por palabras y por código, y avisa la causa.
- Pantalla «Buscar» (`/buscar/`), ahora la página de inicio: pasajes de los documentos que la persona puede leer, con título, páginas, sección, departamento y un extracto alrededor de lo buscado. Filtro por departamento y «Mostrar más resultados». Funciona sin JavaScript; con HTMX solo cambia la lista. Si la IA no está disponible, avisa que los resultados son solo por palabras.
- Comando `evaluar`: corre las 100 preguntas de referencia con la búsqueda real y guarda un reporte en JSON y en texto: Recall@10, MRR, abstención, fugas y tiempos, por tipo de pregunta. Guarda también las señales de cada búsqueda, para entrenar después el detector de «no hay respuesta». Solo en desarrollo, nunca en CI.
- Memoria de vectores de pregunta por persona (24 h): repetir una búsqueda no gasta cuota de la IA. Guarda un hash, nunca el texto.
- Base de carga con 100,000 fragmentos y comando `medir_busqueda` (`docs/operacion/carga.md`).
- Aviso «No encontré pasajes que respondan claramente» en la búsqueda, con los pasajes más parecidos debajo. Lo decide una neurona propia sobre tres señales de la búsqueda, entrenada con la evaluación (`entrenar_abstencion`, ADR 0020): detecta 40 % de las preguntas sin respuesta y nunca se activó con una que sí la tenía.
- Informe de la fase 6 (`docs/evaluacion/fase-6.md`): reranker, modelos de vectores, abstención y modelo del chat, con su gasto de cuota.

### Cambiado

- La búsqueda es unas 40 veces más rápida con 100,000 fragmentos: p95 de 336 ms, antes 18 s (ADR 0019). Las políticas de RLS calculan los permisos una vez por consulta, no por fila, con la misma regla; sin JIT mientras se actúa como una persona; y la búsqueda por palabras y por código usa sus índices.
- Con muchas coincidencias, la búsqueda por palabras prefiere los fragmentos que tienen al menos dos palabras de la pregunta.
- Rol nuevo `motor_search` en PostgreSQL, sin inicio de sesión. Si tu volumen es anterior, ver `docs/operacion/arranque.md`.
- Se confirma `gpt-oss-20b` como modelo del chat (ADR 0011). Se descartan el reranker de Cloudflare, otros modelos de vectores y `department_id` en `chunk`.

### Corregido

- Si Cloudflare cortaba la conexión a mitad de la respuesta, la búsqueda fallaba en vez de seguir por palabras.

### Seguridad

- Las búsquedas por palabras y por código corren en dos funciones de la base que aplican la regla de lectura por su cuenta, con un rol que no puede iniciar sesión ni escribir (ADR 0019). La aplicación vuelve a filtrar su resultado.
- Las políticas de RLS reescritas tienen la misma regla que la aplicación, comprobada en cada combinación.
- 0 fugas en la evaluación real con las 100 preguntas de referencia.
- Revisión de seguridad de la fase 6 en el modelo de amenazas.

## 0.5.0 - 2026-12-16

Fase 5: ingesta.

### Agregado

- Ingesta en segundo plano: al subir un documento o una versión se crea su trabajo en la misma transacción, y Celery lo procesa al confirmarse. Etapas: validar, extraer y publicar.
- Extracción de texto por página con coordenadas en PDF, y de texto en Markdown y Word. Las páginas sin texto quedan marcadas para OCR.
- Una versión nueva se activa solo al terminar de procesarse; mientras tanto, la anterior sigue disponible. Si dos versiones terminan en desorden, queda activa la más nueva.
- La biblioteca muestra «Procesando» y, si algo falla, la causa y qué hacer: archivo dañado, faltante o demasiados intentos.
- Recuperación: un trabajo cuyo worker murió, o cuyo mensaje se perdió, se retoma solo cada 5 minutos, sin duplicar páginas. Tres intentos como máximo; los errores de red se reintentan con espera creciente.
- Rol `motor_worker` en PostgreSQL para el worker, con permisos tabla por tabla (ADR 0015). Las páginas solo las lee quien puede leer el documento.
- Limpieza del texto extraído: quita encabezados y pies que se repiten, números de página sueltos y une palabras cortadas por guion.
- Fragmentación por estructura: título, párrafo y oración, con unos 500 tokens y 75 de solapamiento, contados con el tokenizador real de bge-m3. Un fragmento nunca mezcla secciones y guarda la ruta de títulos; las tablas no se parten si caben y, si no, repiten su encabezado.
- Cada fragmento guarda su zona en cada página del PDF, para resaltar la cita en el visor.
- `scripts/fetch_tokenizer.py` descarga el tokenizador de una versión fija y comprueba su huella; CI lo guarda en caché.
- Vectores de cada fragmento con bge-m3 en Cloudflare Workers AI, por lotes y con un índice HNSW para el modelo activo. Las pruebas usan un adaptador simulado, sin red ni cuota.
- Un fragmento con el mismo texto que otro ya vectorizado reutiliza su vector: una versión nueva solo paga lo que cambió (ADR 0016).
- Si se agota la cuota diaria de la IA, el documento lo dice y explica cuándo se renueva; los errores de red de la IA se reintentan solos.
- Extractor aislado en su propio contenedor, sin internet ni base de datos, de solo lectura y con topes de memoria y CPU (ADR 0017).
- Word con páginas reales y coordenadas: LibreOffice lo convierte a PDF antes de leerlo.
- OCR en español con Tesseract para las páginas escaneadas, con la posición de cada línea.
- La imagen de producción descarga y comprueba el tokenizador al construirse.
- Avance en vivo en la página del documento: etapa, paso y página que se está leyendo, por WebSocket. Al terminar, la página se actualiza sola.
- Botón «Reintentar» en una versión que no se pudo procesar, por ejemplo cuando se agotó la cuota de IA. Solo para editores y responsables; queda en la bitácora.
- Historial por etapa de cada trabajo: cuándo empezó y terminó cada intento, y si se completó, falló o se interrumpió.

### Cambiado

- Al subir una versión, el aviso dice que será la activa cuando termine de procesarse.
- Con extractor aislado, la web ya no abre los PDF al subirlos: le pide el número de páginas al extractor.
- Si ninguna versión se pudo procesar, el documento ya no dice que se está procesando.

### Corregido

- El cliente del extractor no cerraba la conexión cuando recibía un error.

### Seguridad

- Extractor aislado: LibreOffice, Tesseract y pdfium leen los archivos en un contenedor sin internet ni base de datos; con él, ni la web ni el worker abren archivos subidos.
- Rol `motor_worker` con permisos tabla por tabla y RLS en páginas, fragmentos, vectores, trabajos e historial: solo los ve quien puede ver el documento, y nadie los escribe desde la web.
- El WebSocket del avance exige sesión y un origen permitido, y deja de enviar si la persona pierde el acceso. La ruta de reintento entró a la matriz de permisos.
- Revisión de seguridad de la fase 5 en el modelo de amenazas.

## 0.4.0 - 2026-12-15

Fase 4: biblioteca.

### Agregado

- Biblioteca: listado de los documentos que cada persona puede ver y subida de PDF, Word y Markdown para editores y responsables, con título, departamento y visibilidad.
- Validación por contenido real: rechaza extensiones falsas, archivos cifrados, dañados, vacíos, con demasiadas páginas o que exceden el tamaño máximo, y bombas ZIP en Word. Cada mensaje dice qué hacer.
- Subida con barra de progreso: porcentaje, megabytes enviados, tiempo restante y opción de cancelar. Un archivo que excede el máximo se detiene antes de enviarse. Sin JavaScript, el formulario funciona igual.
- Tamaño máximo configurable con `LIBRARY_MAX_UPLOAD_MB`: 50 MB por omisión. El tamaño se vuelve a comprobar en el servidor mientras llega el archivo, y lo que excede no se guarda.
- Un mismo contenido se guarda una vez, sin avisar de la coincidencia.
- Row-Level Security en documentos y versiones: la base solo deja ver lo legible o lo que la persona administra, y solo editores y responsables crean documentos.
- La bitácora registra cada subida, sin el título ni el contenido.
- ADR 0014: almacenamiento de archivos (disco local; Cloudinary en línea) y validación.
- Página de cada documento con sus datos, versiones y accesos.
- Versiones: el editor sube una nueva y queda activa; las anteriores se conservan. En la fase 5 se activará al terminar de procesarse.
- Título y etiquetas editables por editores y responsables.
- Responsables: cambiar quién lo puede leer y compartir con una persona o un departamento hasta una fecha. Al vencer, el acceso deja de funcionar al instante, también en la base.
- Archivar, restaurar y eliminar para siempre (solo documentos archivados, con confirmación). Un archivo se borra del almacén solo si ningún otro documento lo usa, de cualquier departamento.
- Vista de archivados para responsables.
- Cada acción queda en la bitácora con nombres legibles.
- Búsqueda en la biblioteca por título o etiqueta, con filtros por departamento, etiqueta, tipo y visibilidad. Los filtros quedan en la dirección de la página y nunca amplían lo que la persona puede ver. Paginación de 50 en 50.
- Subida de hasta 20 archivos a la vez, cada uno con su barra de progreso. Si uno falla, los demás siguen y al final se ve cuáles entraron. Sin JavaScript también acepta varios.
- Archivar o restaurar varios documentos marcados en el listado, para responsables.
- Descarga autorizada de la versión activa o de una anterior: revisa las dos barreras, entrega el archivo como adjunto sin caché y deja registro en la bitácora.

### Corregido

- Un formulario inválido enviado a un documento ajeno o inexistente respondía con error del servidor; ahora responde «no encontrado», igual en los dos casos.

### Seguridad

- Matriz de permisos por ruta: cada ruta de documento, con cinco tipos de intruso y con datos válidos o vacíos, responde igual que con un documento inexistente y no cambia nada. Una ruta nueva sin revisar hace fallar la prueba.
- Pruebas de archivos hostiles: Markdown con `<script>`, HTML disfrazado de PDF, nombres con rutas o saltos de línea, y deduplicación que no revela archivos de otros departamentos.
- Revisión de seguridad de la fase 4 en el modelo de amenazas, con los riesgos aceptados.

## 0.3.0 - 2026-12-15

Fase 3: identidad y acceso.

### Agregado

- Bitácora de auditoría (`audit_event`): solo admite inserciones, también para el dueño de la tabla, y rechaza secretos o contenido en el detalle.
- Inicio de sesión real con límite de intentos por cuenta y por IP, y cierre de sesión.
- Alta por invitación (`manage.py invitar`) y recuperación de contraseña por correo.
- Verificación en dos pasos opcional con app de autenticación (código QR o clave) y códigos de respaldo.
- Página de seguridad de la cuenta: sesiones abiertas con cierre a distancia y cambio de contraseña.
- Mailpit en Docker para ver los correos de desarrollo (ADR 0013).
- Departamentos y membresías con rol por departamento: lector, editor y responsable. Cada cambio queda en la bitácora.
- `DocumentAccessPolicy`: la regla única de quién lee y quién administra, con su matriz de pruebas.
- Base de la segunda barrera: funciones de PostgreSQL para Row-Level Security y `acting_as`, que fija a la persona en la transacción. Una prueba comprueba que ambas barreras deciden igual en 360 combinaciones.
- Pantalla de personas: invitar, cancelar invitaciones, desactivar (cierra sus sesiones al instante), reactivar y cambiar el rol de plataforma.
- Pantallas de departamentos: crear, renombrar, archivar y gestionar miembros y roles. El responsable solo ve los suyos.
- Pantalla de bitácora para administración y auditoría, con filtros por tipo, persona y fechas, nombres legibles y exportación a CSV protegida contra fórmulas. Cada exportación queda registrada.
- Menú de la cuenta según el rol de cada persona.

### Cambiado

- Las pruebas aplican las migraciones reales, para cubrir triggers y reglas de la base.
- El nombre visible del producto pasa de Glosa a Docta, con su icono, porque otro software de IA en México ya se llama Glosa.

## 0.2.0 - 2026-12-15

Fase 2: sistema de diseño.

### Agregado

- `PRODUCT.md` con usuarios, propósito y principios del producto.
- `DESIGN.md` con la dirección "Gaceta institucional, versión clara": paleta grafito y chartreuse, letra Onest y temas claro y oscuro.
- Marca Glosa: logotipo, iconos para navegador y teléfono, y portada de inicio de sesión con entrada animada.
- CSS propio con tokens y capas, sin compilación (ADR 0012).
- Componentes de plantilla con django-cotton y catálogo interno.
- Prototipo navegable de Chat, Biblioteca, Documento e inicio de sesión con datos ficticios y HTMX, disponible solo con `DEBUG`.
- Pruebas de contraste AA y del prototipo; revisión de accesibilidad con axe-core.

### Cambiado

- ADR 0005: la parte de estilos queda reemplazada por el ADR 0012 (CSS propio en lugar de Tailwind).

## 0.1.0 - 2026-12-14

Fases 0 y 1: definición del proyecto y cimientos.

### Agregado

- Plan de desarrollo por fases, producto, modelo de amenazas y 11 decisiones de arquitectura.
- Guía de entorno y prueba de conexión con Cloudflare Workers AI.
- Reglas de commits, ramas y versiones.
- Proyecto Django 5.2 con configuración por ambiente validada al arrancar.
- Usuario propio con UUIDv7 y correo único sin distinguir mayúsculas.
- Docker Compose con PostgreSQL 17 + pgvector, Valkey, migraciones, aplicación, worker y beat.
- Roles de base de datos separados para migraciones y aplicación.
- Logs JSON con identificador de petición y datos sensibles enmascarados.
- Errores de la API como Problem Details y verificación de salud.
- CI con estilo, tipos, límites entre módulos, pruebas, migraciones, secretos y dependencias.
