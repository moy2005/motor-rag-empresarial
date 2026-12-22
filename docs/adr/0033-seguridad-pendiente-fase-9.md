# 0033. CSP, límite de subida, 2FA cifrado y roles sin superusuario

**Estado:** aceptada · **Fecha:** 2026-12-21

## Contexto

Cuatro pendientes de seguridad quedaron asignados a la fase 9 (`docs/seguridad/amenazas.md`):

- **CSP:** solo tenían CSP las páginas de documentos y sus imágenes.
- **Subidas:** sin JavaScript, una petición podía traer 1 GB a disco antes de validarse, y nadie tenía un tope.
- **2FA:** el secreto de las apps de autenticación se guardaba en claro (ADR 0013).
- **Roles:** `motor_worker` y `motor_search` solo se podían crear con superusuario, y Neon no da uno.

## Decisión

**CSP en toda la aplicación.** Un middleware pone a cada respuesta una política de mismo origen:
- Sin scripts ni estilos en línea, y sin `eval`. HTMX ya corre con `allowEval: false`.
- Sin marcos, ni para mostrar otras páginas ni para que otras muestren las nuestras.
- Una vista que pone una CSP más estricta, como las de documentos, la conserva.

También agrega `Permissions-Policy` (sin cámara, micrófono, ubicación, pagos ni USB) y `Cross-Origin-Resource-Policy: same-origin`. Una prueba recorre todas las plantillas buscando lo que la CSP bloquearía, para que una regresión falle en CI y no en el navegador de alguien. El administrador de Django, que solo existe con `DEBUG`, queda fuera.

**Límite de subida por persona.**
- Cada persona puede subir hasta 100 archivos y 300 MB en 24 horas. Se configura con `LIBRARY_DAILY_UPLOAD_FILES` y `LIBRARY_DAILY_UPLOAD_MB`.
- Cuenta lo que dice la bitácora, que registra cada subida y su tamaño aunque la persona ya no pueda ver el documento. Cuentan los documentos nuevos y las versiones.
- Se revisa antes de guardar el archivo.
- Una petición nunca trae a disco más de lo que cabe en un día: el corte por tamaño baja de 1 GB a 300 MB. **Corrección:** no se cumplía con ASGI, que guarda el cuerpo antes de aplicar ese corte. Se resolvió en el [ADR 0035](0035-limites-antes-de-django.md).

**Secreto de 2FA cifrado.**
- Se guarda con Fernet (AES y HMAC), de la biblioteca `cryptography`. No se escribe cifrado propio.
- La llave se deriva de `SECRET_KEY` con HKDF, con un propósito propio.
- Para cambiar `SECRET_KEY` sin romper el 2FA de nadie, la anterior se deja en `SECRET_KEY_FALLBACKS`.
- Una migración cifra los secretos que ya existían. Lo guardado lleva la versión del formato, y lo que no está cifrado se rechaza.

**Roles sin superusuario.** La creación se parte en dos scripts:
- `roles.psql` lo corre quien administra el servidor. Le basta tener CREATEROLE, CREATEDB y BYPASSRLS, como el dueño de un proyecto en Neon.
- `database.psql` lo corre `motor_migrator`, dueño de la base.

En Docker y en CI los corre `docta_admin`, un rol con esos mismos permisos y sin superusuario. Así cada arranque prueba el camino de Neon. Solo las extensiones siguen necesitando superusuario en Docker; en Neon las crea el dueño.

## Alternativas

- **CSP con `nonce`:** no hace falta, porque no hay nada en línea. Un `nonce` obligaría a no guardar páginas en caché.
- **Límite por departamento:** un abuso viene de una cuenta, así que el límite es por persona. El de departamento puede agregarse si hace falta.
- **Contar las subidas desde las versiones:** con RLS, la persona solo ve las que todavía puede leer, y podría subir más perdiendo el acceso.
- **Cifrado propio con la biblioteca estándar:** Python no trae AES, y un cifrado hecho a mano es justo lo que una auditoría reprueba.
- **Una llave aparte para el 2FA:** sería una variable más que perder. Si `SECRET_KEY` se filtra, ya se pueden falsificar sesiones.

## Consecuencias

- Se agrega la dependencia `cryptography`, de uso muy extendido y con ruedas para Linux.
- Perder `SECRET_KEY` sin dejarla en `SECRET_KEY_FALLBACKS` desactiva en la práctica el 2FA de todos: tendrían que entrar con un código de respaldo y volver a activarlo.
- `docta_admin` queda en la base local, sin inicio de sesión.
- Un volumen de Docker que ya existía no cambia. Los scripts solo corren al crear uno nuevo.
