# Auditoría de seguridad, fase 9

**Fecha:** 2026-12-21 · **Versión:** `main` después de los PR 43 y 44

## Resultado

| Gravedad | Encontradas | Corregidas | Abiertas |
|---|---|---|---|
| Crítica | 0 | 0 | 0 |
| Alta | 2 | 2 | 0 |
| Media | 3 | 3 | 0 |
| Baja | 5 | 2 | 3 |

Además, Debian tiene vulnerabilidades **sin arreglo publicado** en los programas de las imágenes: 1 crítica en el extractor, y altas en las dos ([detalle](#vulnerabilidades-sin-arreglo-publicado)).

No se encontró ninguna forma de leer documentos, fragmentos o conversaciones de otra persona o departamento.

## Qué se revisó

- **Código:** cuentas, sesiones, 2FA, invitaciones, permisos, biblioteca, extractor, búsqueda, chat, WebSocket, tableros, logs y configuración de producción.
- **Base de datos:** RLS de cada tabla, permisos de cada rol y las 9 funciones que omiten RLS.
- **Dependencias e imágenes:** pip-audit y Trivy 0.77.0 sobre `uv.lock`, el `Dockerfile` y las dos imágenes de producción.
- **Secretos:** gitleaks.

H1 se comprobó con un ataque real contra la aplicación local, antes y después del arreglo; M1, con uno antes. M1, M2, M3 y B1 tienen pruebas automáticas. Lo demás salió de leer el código.

No se probó en Render ni en Neon, porque Docta todavía no está publicada. Es una revisión propia, no la de un tercero.

## Hallazgos corregidos

### H1. Llenar el disco sin tener cuenta (alta)

Con ASGI, Django guarda en disco el cuerpo completo de una petición antes de revisar sesión, CSRF o tamaño. Una petición de 400 MB a `/entrar/`, sin cuenta, llegó a ocupar al menos 351 MB en disco y después recibió 403. Varias a la vez podían llenar el disco. El límite de 300 MB por petición del [ADR 0033](../adr/0033-seguridad-pendiente-fase-9.md) tampoco se cumplía.

**Arreglo:** tope de 1 MB antes de Django. El de subida solo aplica en sus dos rutas y con sesión iniciada. La misma petición recibe 413 sin guardarse; por trozos, se corta al pasar de 1 MB. Prueba: `test_body_limit.py`.

### H2. Vulnerabilidades altas en herramientas de instalación (alta en Trivy, sin uso en Docta)

La imagen web traía `pip`, con copias internas de `urllib3`, `msgpack` y `setuptools` que tienen 5 vulnerabilidades altas con arreglo, y `uv`, con 5 medias y bajas. Docta no las usa al correr, pero le servirían a quien lograra entrar al contenedor.

**Arreglo:** las imágenes de producción ya no llevan `pip` ni `uv`, y el código es de root. CI revisa las imágenes en cada PR.

### M1. IP inventada (media)

Uvicorn aceptaba `X-Forwarded-For` de cualquiera. Con una IP distinta en cada intento se saltaba el límite de 20 fallos por IP, útil para probar una contraseña común en muchas cuentas, y la bitácora guardaba la IP falsa. El límite por cuenta sí se mantenía.

**Arreglo:** la IP viene del encabezado del proxy (`CLIENT_IP_HEADER`). Prueba: `test_request_origin.py`. **Falta comprobarlo en Render**, en la fase 10.

### M2. Intentos simultáneos (media)

El límite contaba los fallos y después registraba el nuevo. Con 15 intentos a la vez, los 15 probaban la contraseña, aunque el límite es de 5. Aplicaba también al código de 2FA.

**Arreglo:** los intentos de una misma cuenta van por turnos, con un candado de PostgreSQL. Prueba: `test_password_attempts.py`, que falla sin el arreglo.

### M3. Probar contraseñas con una sesión abierta (media)

Cambiar la contraseña, quitar el 2FA y generar códigos piden la contraseña, pero sin límite de intentos ni registro. Quien encontrara una sesión abierta podía probar sin fin.

**Arreglo:** 5 fallos en 15 minutos, y cada uno queda en la bitácora.

### B1. Correos en los logs (baja)

El enmascarado corría antes de agregar el detalle del error. Un error de la base («Key (email)=(…) already exists») dejaba el correo en claro. Ahora se enmascara también ese texto. Prueba: `test_errors_do_not_leak_emails`.

### B2. Error 500 con un número raro en la dirección (baja)

La página de la bitácora y los periodos de los tableros respondían 500 con números enormes o caracteres como `²`. Solo le pasaba a quien ya puede abrirlas.

## Hallazgos abiertos

| ID | Hallazgo (baja) | Por qué se deja |
|---|---|---|
| B3 | Al pedir recuperar la contraseña, la respuesta tarda más si la cuenta existe, porque el correo se manda en ese momento | El mensaje es igual en ambos casos. **Corregido en la fase 10:** el correo sale desde una tarea y sin cuenta se encola lo mismo ([ADR 0041](../adr/0041-correo-por-brevo.md)) |
| B4 | El avance en vivo de un documento sigue abierto si se cierra esa sesión a distancia | Vuelve a revisar el permiso en cada aviso y solo muestra el avance, sin contenido |
| B5 | La búsqueda no tiene límite por persona de vectores nuevos | Una pregunta gasta una fracción de neurona. Si alguien agota la cuota, la búsqueda sigue por palabras |

## Vulnerabilidades sin arreglo publicado

Datos de Trivy del 2026-12-21. Con arreglo publicado quedan 0 críticas y 0 altas. Sin arreglo:

| Imagen | Críticas | Altas | Dónde |
|---|---|---|---|
| Web y worker | 0 | 15 | util-linux, SQLite, ncurses, systemd, acl, dpkg, perl |
| Extractor | 1 | 40 | Lo anterior, más libxml2, expat, Tesseract, libtiff, curl, GnuPG y otras que instala LibreOffice |

- **La crítica es CVE-2026-6653, en libxml2:** un XML hecho a propósito puede tirar el programa que lo lee. LibreOffice usa libxml2 con el contenido de los Word que suben las personas, así que se considera alcanzable.
- **Qué lo limita:** solo editores y responsables suben archivos. El extractor corre sin permisos de root, sin internet, sin secretos, sin acceso a la base, de solo lectura y con topes de memoria y tiempo. Si un archivo lo tira, falla ese documento o se detiene la extracción; no se exponen datos de la base.
- **En línea:** el plan gratuito no lleva LibreOffice ni Tesseract ([ADR 0017](../adr/0017-extractor-aislado.md)).
- **Web y worker:** Docta usa PostgreSQL, no SQLite, y no llama a los demás programas. Corre sin root.
- **Cómo se cierran:** cuando Debian publique el arreglo, CI falla hasta que la imagen lo tenga. Los builds de CI parten de la imagen base más reciente.

## Sin hallazgos

- **Permisos:** cada lectura pasa por la política de Python y por RLS. Hay 18 tablas con RLS forzado. Las funciones que lo omiten fijan `search_path` y no se pueden ejecutar con `PUBLIC`.
- **Vistas:** todas exigen sesión, menos entrar, salir, recuperar la contraseña y aceptar una invitación. Los tableros y la gestión responden 404 a quien no le tocan.
- **Inyección:** todo el SQL lleva parámetros. Lo único que se arma con texto son nombres fijos del código. LibreOffice y Tesseract se llaman sin shell.
- **HTML:** el único contenido marcado como seguro es el código QR, que genera Docta. Sin `csrf_exempt`.
- **Sesiones:** la llave cambia al entrar, y desactivar una cuenta o cambiar la contraseña cierra sesiones.
- **Tokens:** los enlaces de invitación y los códigos de respaldo se guardan con hash; el secreto de 2FA, cifrado. Un código no sirve dos veces.
- **Bitácora:** la aplicación solo puede insertar.
- **Extractor:** sin red externa, sin secretos, de solo lectura y con topes.

## SBOM

CI genera en cada PR la lista de todo lo que lleva cada imagen, en formato CycloneDX: artefactos `sbom-web` y `sbom-extractor`. No se guardan en el repositorio porque quedarían viejos.
