# 0005. Interfaz con Django y HTMX

**Estado:** aceptada; la herramienta de estilos la reemplaza el [0012](0012-estilos-css-propio.md) · **Fecha:** 2026-12-14

## Contexto

Se requiere que la interfaz se desarrolle en Python.

## Decisión

Plantillas de Django, HTMX, django-cotton y Tailwind con su ejecutable independiente. Los PDF se muestran como imágenes generadas en el servidor, con el resaltado en HTML.

## Alternativas

- **React:** descartado por requisito del proyecto.
- **Reflex o NiceGUI:** Python puro, pero con menos control sobre accesibilidad, marcado y diseño.
- **pdf.js:** agrega una aplicación JavaScript grande y entrega el PDF completo al navegador.

## Consecuencias

- Un lenguaje, y permisos en un solo lugar.
- Queda un mínimo de JavaScript para desplazamiento, foco y atajos.
- Hay que ofrecer una vista de texto, porque una imagen no es accesible.
