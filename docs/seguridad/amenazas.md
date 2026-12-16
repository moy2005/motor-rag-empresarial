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
| A2 | Probar identificadores ajenos (I) | UUIDv7 y 404 idéntico | Misma respuesta para ajeno e inexistente | 4 |
| A3 | Ver respuestas viejas tras perder acceso (I) | Revisar acceso al mostrar y al reenviar historial | Revocar y reabrir la conversación | 7 |
| A4 | Caché compartida entre alcances (I) | Alcance dentro de la clave | Misma pregunta, dos personas | 7 |
| A5 | Instrucciones ocultas en un documento (T, E) | Contenido delimitado, LLM sin herramientas, salida saneada | Corpus de documentos hostiles | 7 |
| A6 | Enlace o imagen en la respuesta que extrae datos (I) | Sin HTML ni recursos remotos; CSP | Respuesta simulada con imagen externa | 7 |
| A7 | Archivo que agota recursos (D) | Límites de tamaño, páginas y tiempo; proceso aislado | Bomba ZIP, PDF enorme | 4, 5 |
| A8 | Vulnerabilidad en el extractor (E) | Contenedor sin red ni root | Intento de salida de red desde el extractor | 5 |
| A9 | Robo o fijación de sesión (S) | Cookies seguras, rotación, 2FA | Atributos de cookie, rotación al entrar | 3 |
| A10 | CSRF y WebSocket de otro sitio (S, T) | Token CSRF y `Origin` | Conexión con origen ajeno | 3, 5 |
| A11 | Fuerza bruta (S) | Límite por cuenta e IP; errores uniformes | Intentos repetidos | 3 |
| A12 | Administrador se concede acceso sin rastro (R, E) | Auditoría inmutable | `UPDATE` y `DELETE` rechazados por la base | 3 |
| A13 | La deduplicación revela archivos ajenos (I) | Nunca informar la coincidencia | Subir un archivo existente en otro departamento | 4 |
| A14 | Contenido en logs o errores (I) | Enmascarado central | Buscar textos señuelo en los logs | 1, 9 |
| A15 | Agotar la cuota de IA (D) | Cuota por usuario y global | Superar la cuota | 7 |
| A16 | Secretos publicados en GitHub (I) | Gitleaks en pre-commit y CI | Secreto de prueba bloqueado | 1 |
| A17 | Dependencia comprometida (T) | Lockfile con hashes y análisis | CI | 1 |

## Riesgos aceptados

- Quien puede leer un documento puede copiarlo. No se intenta impedirlo; se registra el acceso.
- En el plan gratuito, fragmentos y preguntas pasan por Cloudflare y los datos residen en Neon. Solo se permiten documentos no confidenciales.
- El extractor de la fase gratuita en línea no tiene contenedor propio: se compensa con límites estrictos, proceso separado y solo PDF con texto y Markdown.
