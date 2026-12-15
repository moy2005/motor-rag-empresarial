---
version: 1
slug: "ui-templates-chat-index-html"
primary_target: "ui/templates/chat/index.html"
related_targets: ["ui/templates/library/index.html","ui/templates/library/document.html"]
---

# Chat con evidencia (superficie principal de la aplicación)

Modo: Operate. Escritorio primero (1440), tableta 768 y móvil 375.

Audiencia y tarea: un empleado con una duda concreta pregunta, lee la respuesta y la comprueba en la página citada antes de usarla. Acción principal: preguntar; secundaria: abrir una cita.

Restricciones: Django + HTMX + django-cotton, sin React ni Node; JavaScript propio mínimo; el PDF se muestra como imagen por página con capa de resaltado en HTML y vista de texto equivalente. Datos de ejemplo ficticios y rotulados como tales.

Las mismas reglas visuales rigen Biblioteca y Documento.

Revisión 1 de la persona (14/12/2026): "muy confusa"; pidió conservar el estilo, hacerlo más moderno, otras fuentes y otra paleta. Eligió grafito y chartreuse, y la letra Onest.

## Direction contract

THESIS: Cada respuesta se lee como un extracto oficial que se comprueba en un clic: documento, página y pasaje marcado. Rechaza el chat de burbujas centrado con fichas de fuente debajo.

OWN-WORLD: Barra lateral grafito; papel claro (#F4F4F0) y tinta (#151515); filetes finos y doble filete bajo marca y visor en lugar de tarjetas y sombras. Chartreuse de marcatextos (#E6F57A) reservado a la evidencia. Onest en toda la interfaz, en frase normal, sin mayúsculas condensadas. Botones de tinta con radio de 6 px.

STORY: La persona entiende que cada afirmación tiene domicilio, confía porque lo comprueba en un clic y vuelve a preguntar.

FIRST VIEWPORT: Barra grafito de 248 px (marca, Nueva pregunta, navegación con iconos, Recientes, cuota "Te quedan N preguntas hoy"); al centro, título de la conversación con selector "Buscar en", pregunta a 28 px, respuesta a 17 px y 62ch, "Fuentes de esta respuesta" con título, "Página · Artículo · Departamento" y acción; caja de pregunta al pie. A la derecha, visor con título del documento, "Página 14 de 32 · Fuente 1" y la página con el pasaje en chartreuse. Firma: al activar una cita el visor salta a la página, el marcatextos se dibuja de izquierda a derecha y la fila de la fuente se marca "Abierta" y luego "Revisada".

FORM: Gaceta institucional, candidata 6 de la lista ordenada; seed:12028efdb38f6abb.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
