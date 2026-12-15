# 0006. Sesiones con cookie

**Estado:** aceptada · **Fecha:** 2026-12-14

## Contexto

La interfaz y el servidor comparten dominio, y revocar un acceso debe ser inmediato.

## Decisión

Sesiones de Django en base de datos, con cookie `HttpOnly`, `Secure` y `SameSite=Lax`, y protección CSRF.

## Alternativas

- **JWT en el navegador:** expuesto a XSS y difícil de revocar.

## Consecuencias

- Cerrar una sesión remota es borrar una fila.
- La API externa usará tokens propios, revocables y guardados como hash.
