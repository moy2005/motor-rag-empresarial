# 0012. Estilos con CSS propio, sin Tailwind

**Estado:** aceptada · **Fecha:** 2026-12-14 · **Reemplaza en parte a:** [0005](0005-interfaz-django-htmx.md) (solo la herramienta de estilos)

## Contexto

El ADR 0005 eligió Tailwind con su ejecutable independiente. En la fase 2 se definió el sistema de diseño "Gaceta institucional" con tokens en variables CSS. El ejecutable de Tailwind 4.3 pesa 103 MB y exige un paso de compilación del CSS en desarrollo, en CI y en la imagen de Docker.

## Decisión

CSS escrito a mano, sin paso de compilación:

- `ui/static/css/tokens.css`: colores, tipografía, espacio y movimiento, con tema claro y oscuro.
- `ui/static/css/base.css` y un archivo por componente, agrupados con capas (`@layer`) y anidamiento nativo.
- Django los sirve con WhiteNoise, que añade huella al nombre y compresión.

## Alternativas

- **Tailwind standalone:** utilidades consistentes, pero 103 MB de binario, compilación y plantillas llenas de clases largas.
- **Sass:** también necesita compilar; las variables y el anidamiento ya existen en CSS.

## Consecuencias

- Cero descargas y cero compilación; los estilos se editan y se ven al recargar.
- Los componentes de django-cotton llevan clases semánticas cortas, más legibles en las plantillas.
- La disciplina de tokens depende de revisión: ningún color ni medida fuera de `tokens.css` (lo vigila una prueba).
- Navegadores mínimos: los que soportan `@layer` y anidamiento (Chrome 120, Firefox 117, Safari 17.2).
