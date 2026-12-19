# 0004. Extracción con pypdfium2

**Estado:** aceptada · **Fecha:** 2026-12-14

## Contexto

Se necesita texto, coordenadas e imágenes de página, sin cerrar la puerta a una edición comercial.

## Decisión

`pypdfium2` para texto, coordenadas e imágenes; `pdfplumber` para tablas. *Las tablas cambiaron en el [ADR 0024](0024-tablas-por-filas.md).*

## Alternativas

- **PyMuPDF:** rápido y completo, pero con licencia AGPL o comercial.

## Consecuencias

- Licencias permisivas.
- La detección de columnas y bloques requiere trabajo propio.
- El extractor queda tras un puerto y puede cambiarse.
