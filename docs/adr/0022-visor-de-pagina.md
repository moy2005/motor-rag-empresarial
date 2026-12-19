# 0022. Visor de página: la imagen se dibuja aparte y la frase se ubica al mostrarla

**Estado:** aceptada · **Fecha:** 2026-12-19

## Contexto

Al abrir una cita, la persona debe ver la página del documento con la frase resaltada, al lado de la respuesta (PLAN, fase 7). Hay tres problemas:

- Los archivos no son de confianza y la web no abre PDF (ADR 0017).
- La imagen de una página es contenido: necesita el mismo permiso que el texto.
- La cita guarda una posición en el fragmento (ADR 0021), no en la página. El fragmento tiene el texto limpio: sin saltos de línea, guiones de corte ni bordes de tabla.

## Decisión

- **Imagen, no el PDF.** El extractor dibuja una página con `POST /render/pdf/<n>` y convierte Word con `POST /convert/docx`: el mismo PDF del que salieron las coordenadas. Cada dibujo corre en su propio proceso, sin las variables de la aplicación, y se corta a los 20 segundos. Tiene sus propios lugares, para no esperar detrás de la ingesta.
- **PNG con la biblioteca estándar.** 1200 píxeles de ancho, unos 100 a 180 KB por página. No se agrega Pillow.
- **Se guarda junto al archivo**, en `derivados/<clave del archivo>/`, la primera vez que alguien la abre. Se borra con el archivo. No es una desnormalización de la base: se puede volver a generar y depende solo del contenido, que no cambia.
- **Permiso en cada petición.** `/paginas/<versión>/<n>.png` pasa por `DocumentAccessPolicy` y RLS antes de tocar el archivo, aunque la imagen ya exista. Sin permiso, versión anterior o página inexistente: el mismo 404. Va con `no-store`.
- **La frase se ubica al mostrarla**, comparando solo letras y números con las líneas de la página. Si se repite, gana la que está en la zona del fragmento. Si la página la corta, se marcan las líneas que contiene. Si no aparece, la pantalla lo dice en vez de marcar algo parecido.
- **Vista de texto** de la misma página, con la frase en `<mark>`: para lectores de pantalla, para Markdown y para cuando no hay imagen.
- **Las marcas son SVG** sobre la imagen, sin estilos en línea: funcionarán con la CSP de la fase 9.
- **Una dirección por cita**, `/preguntar/cita/<mensaje>/<número>/`. Con HTMX trae solo el visor; sin JavaScript, la conversación completa con el visor abierto.

## Resultado

En el corpus de evaluación, las **363** frases de documentos con coordenadas se ubicaron completas: 272 de PDF, 59 de Word y 32 de escaneos con OCR. Dibujar una página tarda cerca de 1 s la primera vez (Word, unos 2.5 s) y 0.1 s después.

## Alternativas

- **pdf.js en el navegador:** entrega el PDF completo, pesa más que todo el JavaScript permitido y no sirve para Word.
- **Dibujar todas las páginas al subir:** gasta tiempo y disco en páginas que nadie abre.
- **Guardar el rectángulo en la cita:** habría que recalcularlo si la página se vuelve a procesar.
- **Resaltar la zona del fragmento:** hasta 500 tokens; no dice cuál es la frase.

## Consecuencias

- **Plan gratuito, sin extractor:** la web dibuja el PDF en un proceso aparte, pero en el mismo contenedor. Word y Markdown se ven solo como texto.
- En el plan gratuito de Render el disco se vacía en cada reinicio: las imágenes se vuelven a dibujar.
- El ancho de una frase dentro de la línea se calcula como si todas las letras midieran lo mismo; el borde puede quedar una o dos letras corrido.
- En páginas guardadas con rotación, las coordenadas pueden no coincidir con la imagen. El corpus no tiene ninguna.
