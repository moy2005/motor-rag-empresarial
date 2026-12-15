# Cambios

Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/). El proyecto usa [Versionado Semántico](https://semver.org/lang/es/).

## Sin publicar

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
