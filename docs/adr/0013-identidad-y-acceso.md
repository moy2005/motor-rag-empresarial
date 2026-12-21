# 0013. Identidad: sesiones, verificación en dos pasos y límite de intentos

**Estado:** aceptada · **Fecha:** 2026-12-15

## Contexto

La fase 3 necesita inicio de sesión, invitaciones, recuperación de contraseña, verificación en dos pasos (2FA) y sesiones que se puedan cerrar a distancia, con presupuesto de $0 y sin servicios externos en desarrollo.

## Decisión

- **Sesiones:** motor propio sobre el de base de datos de Django (`identity_session`), con la persona, la IP y el navegador. Cerrar una sesión remota es borrar su fila. La interfaz usa un `public_id`; la llave de sesión nunca sale del servidor. Amplía el ADR 0006.
- **2FA opcional para todos**, con apps de autenticación (TOTP, RFC 6238) y 10 códigos de respaldo de un solo uso. El TOTP es una implementación propia de unas 30 líneas, probada con los vectores del RFC, para no sumar una dependencia. Un código no se acepta dos veces.
- **Límite de intentos** con la bitácora: 5 fallos por cuenta o 20 por IP en 15 minutos bloquean el inicio de sesión. No hace falta Redis y el bloqueo es el mismo en todos los procesos. Los correos que no existen se bloquean igual, para no revelar cuáles sí.
- **Alta solo por invitación**, con enlace de un solo uso que vence en 7 días. Recuperación con el enlace sin estado de Django, que vence en una hora y deja de servir al cambiar la contraseña; al usarlo se cierran todas las sesiones.
- **Enlaces y códigos se guardan como hash** (SHA-256): son aleatorios y largos, así que un hash lento no aporta.
- **Correo:** en desarrollo llega a Mailpit, un buzón local que no envía a internet. Sin servidor configurado, el correo se descarta y solo se registra que existió. El proveedor real se elige en la fase 10, con aprobación.

## Alternativas

- **django-otp o pyotp:** resuelven lo mismo con más superficie; el algoritmo es corto y estable.
- **django-axes para los intentos:** otra tabla y otra configuración; la bitácora ya guarda los fallos.
- **2FA obligatoria:** se decidió opcional para no sumar un paso a quien solo consulta. Puede volverse obligatoria por rol más adelante.

## Consecuencias

- El secreto TOTP se guardaba en claro, como en la mayoría de las implementaciones. Desde la fase 9 se guarda cifrado ([ADR 0033](0033-seguridad-pendiente-fase-9.md)).
- El código QR se genera en el servidor con `segno` (Python puro, licencia BSD, sin otras dependencias). La página también muestra la clave para escribirla a mano.
- `auth.W004` se silencia: la unicidad del correo la garantiza el índice sobre `lower(email)`.
