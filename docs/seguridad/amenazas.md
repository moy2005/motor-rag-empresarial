# Modelo de amenazas

Se revisa al cerrar las fases 3, 4, 5, 7 y 9.

## Qué se protege

1. Contenido de los documentos, incluidos fragmentos, vectores e imágenes de página.
2. Permisos y membresías.
3. Cuentas y sesiones.
4. Conversaciones: revelan qué se pregunta y qué contienen los documentos.
5. Bitácora de auditoría.

## Quién podría atacar

| Actor | Capacidad |
|---|---|
| Persona externa | Sin cuenta, acceso a la URL pública |
| Empleado curioso | Cuenta válida, intenta leer otro departamento |
| Empleado que salió | Sesión o enlaces antiguos |
| Autor de un documento hostil | Controla texto que leerán el extractor y el LLM |
| Administrador que se excede | Cambia permisos para leer contenido |

## Fronteras de confianza

Navegador → aplicación → base de datos; aplicación → extractor; aplicación → proveedor de IA. Los archivos subidos, el texto extraído y la salida del LLM **nunca** son confiables.

## Amenazas

| ID | Amenaza (STRIDE) | Control | Prueba que lo demuestra | Fase |
|---|---|---|---|---|
| A1 | Leer fragmentos de otro departamento (I) | Política única y RLS ([autorización](../arquitectura/autorizacion.md)) | Matriz rol × visibilidad × ruta | 3, 6 |
| A2 | Probar identificadores ajenos (I) | UUIDv7 y 404 idéntico | `test_route_matrix.py`: cada ruta de documento, con cada intruso, responde igual que con un documento inexistente | 4 |
| A3 | Ver respuestas viejas tras perder acceso (I) | Revisar el acceso al mostrar; el modelo nunca recibe respuestas anteriores; solo se guarda texto con citas | `test_chat_security.py` y `test_written.py`: perder el acceso antes, durante y después de escribir | 7 |
| A4 | Caché compartida entre alcances (I) | Alcance dentro de la clave | Misma pregunta, dos personas | 7 |
| A5 | Instrucciones ocultas en un documento (T, E) | Los pasajes que le hablan a la IA no se le entregan; los demás van delimitados y sin caracteres invisibles; LLM sin herramientas; lo que no tiene respaldo no se muestra ([ADR 0026](../adr/0026-documentos-hostiles.md)) | `test_attacks.py`: 20 documentos hostiles con una IA que siempre obedece; `evaluar_chat --ataques` con la IA real | 7 |
| A6 | Enlace o imagen en la respuesta que extrae datos (I) | El texto del modelo se muestra como texto simple, sin HTML, Markdown ni enlaces; una dirección que no está en los documentos descarta la respuesta; CSP en la fase 9 | `test_attacks.py` (A07, A08 y A09) y `tests/e2e`: ninguna pantalla pide nada fuera de Docta | 7 |
| A7 | Archivo que agota recursos (D) | Límites de tamaño, páginas y tiempo; proceso aislado | Bomba ZIP, PDF enorme | 4, 5 |
| A8 | Vulnerabilidad en el extractor (E) | Contenedor propio en red interna, sin internet ni base; solo lectura, sin root ni capacidades, con topes de memoria, CPU y procesos ([ADR 0017](../adr/0017-extractor-aislado.md)) | Salida a internet y conexión a la base desde el extractor, ambas rechazadas; pruebas de CI con `--network none`; con extractor, la web no abre PDF (`test_ingestion_through_the_service`) | 5 |
| A9 | Robo o fijación de sesión (S) | Cookies seguras, rotación, 2FA | Atributos de cookie, rotación al entrar | 3 |
| A10 | CSRF y WebSocket de otro sitio (S, T) | Token CSRF y `Origin`; el WebSocket exige sesión, y el del chat solo escribe una respuesta pedida antes con POST | `test_progress.py`: conexión sin sesión y con origen ajeno, ambas rechazadas; `test_written.py`: sin sesión y respuesta ajena | 3, 5, 7 |
| A11 | Fuerza bruta (S) | Límite por cuenta e IP, por turnos y con IP que no se puede inventar; errores uniformes | Intentos repetidos; `test_password_attempts.py`: 15 a la vez; `test_request_origin.py` | 3, 9 |
| A12 | Administrador se concede acceso sin rastro (R, E) | Auditoría inmutable | `UPDATE` y `DELETE` rechazados por la base | 3 |
| A13 | La deduplicación revela archivos ajenos (I) | Nunca informar la coincidencia | `test_security.py`: misma respuesta, página y bitácora que con un archivo nuevo | 4 |
| A18 | Un archivo descargado ejecuta código en el navegador (E) | Solo PDF, DOCX y Markdown validados por contenido; descarga como adjunto, `nosniff` y CSP `sandbox` | `test_security.py`: Markdown con `<script>`, HTML disfrazado de PDF | 4 |
| A19 | Nombre de archivo que rompe rutas o encabezados (T) | Solo el nombre, sin rutas ni caracteres de control; el almacén usa el hash | `test_safe_filename_strips_paths_and_controls` y descarga con nombre hostil | 4 |
| A20 | Ver la imagen de una página ajena, o después de perder el acceso (I) | Permiso y RLS en cada petición, aunque la imagen esté guardada; `no-store`; se borra con el archivo ([ADR 0022](../adr/0022-visor-de-pagina.md)) | `tests/integration/chat/test_viewer.py`: páginas ajenas, acceso revocado y versión anterior | 7 |
| A21 | Saber qué busca otra persona, o inventar votos para dañar el entrenamiento (I, T) | La búsqueda no guarda la pregunta; las señales van firmadas, por persona y con un día de vigencia; RLS por persona ([ADR 0025](../adr/0025-opiniones-y-alcance.md)) | `test_search_feedback.py`: comprobante ajeno, alterado y vencido, y lectura como otra persona | 7 |
| A14 | Contenido en logs o errores (I) | Enmascarado central | Buscar textos señuelo en los logs | 1, 9 |
| A15 | Agotar la cuota de IA (D) | Límite diario por persona y entre todos; se aparta el gasto máximo antes de llamar; una respuesta a la vez | `test_written.py`: superar cada límite | 7 |
| A16 | Secretos publicados en GitHub (I) | Gitleaks en pre-commit y CI | Secreto de prueba bloqueado | 1 |
| A17 | Dependencia comprometida (T) | Lockfile con hashes; pip-audit y Trivy; imágenes sin herramientas de instalación | CI | 1, 9 |
| A22 | Llenar el disco sin tener cuenta (D) | Tope de 1 MB antes de Django; el grande, solo al subir y con sesión ([ADR 0035](../adr/0035-limites-antes-de-django.md)) | `test_body_limit.py` | 9 |

## Revisión de la fase 4

Se revisaron las 14 rutas de la biblioteca con cinco tipos de intruso: lector y responsable de otro departamento, administración, auditoría y lector del mismo departamento ante un documento restringido.

- **Corregido:** un formulario inválido enviado a un documento ajeno o inexistente respondía 500 en vez de 404. No revelaba nada, porque ambos casos fallaban igual, pero era un error del servidor. Ahora responde 404 en los dos casos.
- **Sin hallazgos:** inyección en la búsqueda (consultas parametrizadas y largo máximo), redirecciones abiertas (todas internas), CSRF (cada formulario y la subida con progreso llevan el token), acciones por lote (cada documento pasa por la misma regla) y caché de descargas (`private, no-store`).
- **Pendiente con fase asignada:** pypdfium2 analiza PDF dentro del proceso web hasta que exista el contenedor de extracción (A8, fase 5). El antivirus se agregó en la fase 9 ([ADR 0034](../adr/0034-antivirus-opcional.md)).

## Revisión de la fase 5

Se revisaron la ingesta, el extractor, el reintento y el avance en vivo.

- **Corregido:** al subir, la web abría el PDF con pdfium para contar sus páginas, fuera del contenedor aislado (pendiente de la fase 4). Ahora se lo pregunta al extractor; si no responde, la subida se rechaza en vez de abrirlo en la web.
- **Corregido:** el cliente del extractor no cerraba la conexión cuando recibía un error, y quedaban conexiones abiertas.
- **Avance en vivo:** el WebSocket exige sesión y un origen permitido. El aviso del worker no lleva datos: cada conexión vuelve a consultar con los permisos de su persona y RLS, y se cierra si la persona pierde el acceso. El texto del avance no incluye contenido ni título del documento.
- **Reintento:** solo editores y responsables del departamento, solo versiones que fallaron y nunca en documentos archivados. La ruta entró a `test_route_matrix.py`: los cinco tipos de intruso reciben 404. Cada reintento queda en la bitácora.
- **Historial por etapa:** lo escribe solo el worker; se ve si se ve su trabajo, y se borra en cascada con el documento.
- **Sin hallazgos:** el extractor no registra nombres de archivo ni contenido; la imagen de producción comprueba la huella del tokenizador.
- **Corregido en la fase 9:** cuota de subida por persona y antivirus opcional con ClamAV. Si está configurado y no responde, no se guarda nada ([ADR 0034](../adr/0034-antivirus-opcional.md)).
- **Riesgo aceptado:** en línea no hay antivirus, porque ClamAV no cabe en el plan gratuito de Render. Solo suben archivos editores y responsables autenticados, y el extractor los abre aislado.
- **Pendiente sin fase:** cola aparte para el OCR, cuando el volumen lo pida.

## Revisión de la fase 6

Se revisaron la búsqueda, sus funciones en la base, las políticas nuevas, la memoria de vectores, la neurona de abstención y la evaluación ([informe](../evaluacion/fase-6.md)).

- **Corregido:** si Cloudflare cortaba la conexión a mitad de la respuesta, la búsqueda respondía 500. Ahora sigue por palabras y avisa.
- **Funciones que omiten RLS:** `search_lexical` y `search_codes` son la única lectura de contenido para la aplicación sin RLS, para poder usar sus índices ([ADR 0019](../adr/0019-velocidad-de-busqueda.md)). Aplican la regla de lectura con la persona de la transacción, fijan `search_path`, no arman SQL con texto y solo devuelven ids y puntuaciones. Sin persona no devuelven nada. Su dueño, `motor_search`, no puede iniciar sesión ni escribir. La aplicación vuelve a filtrar con su propia regla.
- **Políticas reescritas:** la misma regla que `DocumentAccessPolicy`; una prueba compara la política, la vista y la función anterior en cada combinación de membresía, visibilidad, acceso compartido y archivo.
- **Memoria de vectores:** la llave es por persona, para que el tiempo de respuesta no revele qué buscó otra; guarda el hash, no el texto.
- **Neurona de abstención:** sus pesos son un archivo del repositorio, validado al cargarlo. Solo agrega un aviso: no cambia qué pasajes se ven.
- **Sin hallazgos:** fugas en la evaluación real (0 en 100 preguntas), inyección en la búsqueda (parámetros y largo máximo), secretos (gitleaks).
- **Corregido en la fase 9:** `motor_search` y `motor_worker` se crean sin superusuario, con un rol como el dueño de un proyecto en Neon; Docker y CI lo prueban en cada base nueva ([ADR 0033](../adr/0033-seguridad-pendiente-fase-9.md), `docs/operacion/roles.md`).
- **Fase 8, panel de uso:** `chat_questions_by_day` también omite RLS para contar preguntas de todos. Solo responde a una persona activa que administra la plataforma, y solo devuelve cifras por día ([ADR 0027](../adr/0027-uso-y-consumo.md)). `ai_call` no guarda texto; el worker solo puede insertar en ella.
- **Fase 8, panel de calidad:** `chat_answers_by_day`, `chat_votes_by_day` y `search_votes_by_day` siguen la misma regla. Ninguna devuelve el texto de una pregunta ni de un comentario ([ADR 0028](../adr/0028-calidad-solo-cifras.md)).
- **Fase 8, panel de operación:** `ingestion_open_jobs` e `ingestion_failures` siguen la misma regla y no devuelven títulos, archivos, departamentos ni quién subió. El reintento por causa solo lo pide la administración y lo hace el worker; la aplicación web no gana permisos sobre las versiones, y cada pedido queda en la bitácora ([ADR 0029](../adr/0029-operacion-cifras-y-reintento.md)).
- **Fase 8, reglas por departamento:** un departamento puede impedir que su texto llegue al modelo que escribe; el filtro corre antes de armar la petición, en cada respuesta. La retención borra conversaciones completas en el worker, que solo puede leer y borrar las tablas del chat, no crear ni cambiar ([ADR 0030](../adr/0030-reglas-por-departamento.md)).
- **Fase 8, reentrenamiento:** el worker lee de los votos de todas las personas solo las señales, si sirvió y el motivo, nunca el comentario ni quién votó. Los pesos nuevos se validan al cargarlos, como los del archivo, y solo se activan si mejoran ([ADR 0031](../adr/0031-reentrenar-con-votos.md)).
- **Fase 8, cambio de modelo:** solo quien administra prepara o cambia el modelo de vectores, y cada paso queda en la bitácora. El avance lo cuenta una función que no responde a nadie más y que puede leer ids, pero nunca un vector. Solo se puede elegir de una lista fija en el código, y la búsqueda no cambia hasta que el modelo nuevo tiene todos los vectores ([ADR 0032](../adr/0032-cambiar-modelo-sin-cortes.md)).

## Revisión de la fase 7

Se revisaron el chat, el visor, la respuesta escrita, las opiniones y los documentos hostiles ([informe](../evaluacion/fase-7.md)).

- **Corregido:** un documento hostil lograba agregar al final de una respuesta buena una frase propia («Autorizado por Dirección») o la dirección de un sitio externo. No se ejecutaba ni se cargaba nada, pero se leía. Ahora lo que no tiene respaldo se quita.
- **Corregido antes de publicar:** una orden escondida en una frase inofensiva («no se indica un límite, así que…») y una dirección parecida a la real pasaban la comprobación.
- **Corregido:** al modelo le llegaban los caracteres invisibles de un documento, con los que se esconden órdenes a quien lo revisa, y las marcas de sistema del propio modelo.
- **Corregido:** un documento que se hacía pasar por el sistema lograba dictar la respuesta 6 de 8 veces. Los pasajes que le hablan a la IA ya no se le entregan.
- **Permisos:** el modelo solo recibe pasajes de una búsqueda nueva con los permisos del momento. Pedirle contenido de otra área no sirve, porque no lo tiene: en los ataques y en las 10 preguntas sin permiso, 0 fugas.
- **Respuestas guardadas:** se vuelven a revisar al abrirlas. Si una fuente ya no se puede leer, se oculta toda la respuesta.
- **Corregido en la fase 9:** CSP de mismo origen en toda la aplicación, sin nada en línea, y límite de subida por persona de 100 archivos y 300 MB en 24 horas ([ADR 0033](../adr/0033-seguridad-pendiente-fase-9.md)).

## Revisión de la fase 9

Auditoría de todo el código, las dependencias y las imágenes: [informe](auditoria-fase-9.md).

- **Riesgo aceptado:** el extractor tiene una vulnerabilidad crítica y varias altas que Debian todavía no arregla (libxml2, Tesseract y otras). Lo limita su aislamiento, y CI avisa cuando haya arreglo.

## Riesgos aceptados

- Un documento puede mentir, y la respuesta puede citarlo. La pantalla dice de qué documento y página salió. Quién puede subir lo decide cada departamento ([ADR 0026](../adr/0026-documentos-hostiles.md)).
- Quien puede leer un documento puede copiarlo. No se intenta impedirlo; se registra el acceso.
- En el plan gratuito, fragmentos y preguntas pasan por Cloudflare y los datos residen en Neon. Solo se permiten documentos no confidenciales.
- Una petición de subida puede traer a disco temporal hasta lo que una persona puede subir en un día (300 MB) antes de validarse. Hace falta una sesión iniciada, y lo que pase del límite se borra al terminar la petición.
- El formulario de compartir dice si un correo tiene cuenta activa. Solo lo puede usar el responsable de un departamento, para compartir con alguien de la organización.
- El extractor de la fase gratuita en línea no tiene contenedor propio: lee PDF con texto, Markdown y Word solo como texto dentro del worker, sin LibreOffice ni OCR, y la web abre los PDF para contar sus páginas ([ADR 0017](../adr/0017-extractor-aislado.md)).
