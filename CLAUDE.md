# Motor RAG Empresarial

Plataforma RAG con permisos por departamento. El plan y las fases están en `PLAN.md`; las decisiones, en `docs/adr/`.

## Reglas

- Trabajar una fase a la vez. No se cierra hasta cumplir todos sus criterios.
- Interfaz en Python: plantillas de Django y HTMX. Sin React, Node ni `package.json`.
- Toda lectura de documentos pasa por `DocumentAccessPolicy`. Nunca filtrar permisos en Python después de consultar.
- Vistas, consumers y tareas solo traducen; la lógica va en `application/` y `domain/`.
- Un módulo solo usa a otro a través de su `api.py`.
- Código en inglés; interfaz y documentación en español.
- Presupuesto de $0: no crear cuentas ni contratar servicios sin aprobación.
- Ningún documento real ni secreto en el repositorio.
- Un cambio de arquitectura requiere un ADR.
- Commits, ramas y versiones según `CONTRIBUTING.md`. Proponer el mensaje de commit; la persona hace el commit.

## Entorno

- Windows 11 con WSL2. Los servicios corren en Docker.
- PostgreSQL del proyecto en el puerto **5434**: el 5432 y 5433 los ocupan las instalaciones locales.
- IA: Cloudflare Workers AI en todos los ambientes. Las pruebas automáticas usan el adaptador simulado, nunca la cuota real.
- Equipo: 16 GB de RAM.
