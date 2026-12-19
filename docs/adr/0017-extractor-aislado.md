# 0017. Extractor aislado con LibreOffice y Tesseract

**Estado:** aceptada · **Fecha:** 2026-12-16

## Contexto

Los archivos que se suben no son de confianza. Leer Word bien exige LibreOffice, y leer escaneos exige Tesseract: dos programas grandes, escritos en C y C++, que procesan justo esos archivos. Un fallo en ellos no debe dar acceso a la base, a los secretos ni a internet. El ADR 0015 dejaba la extracción dentro del worker hasta este paso. Además, el plan gratuito de Render corre todo en un servicio de 512 MB (ADR 0009), donde LibreOffice no cabe.

## Decisión

- **Un contenedor `extractor`** con LibreOffice Writer sin interfaz, Tesseract en español y pdfium. Expone por HTTP `POST /extract/<tipo>` y devuelve una página por línea de JSON, así el worker informa el avance mientras el extractor sigue leyendo.
- **La web tampoco abre PDF:** al subir, para contar páginas y rechazar los cifrados, le pregunta al extractor con `POST /pages/pdf`. Si el extractor no responde, la subida se rechaza con «Intenta de nuevo en unos minutos»; nunca se abre el PDF en la web como respaldo.
- **Aislamiento en Docker Compose:**
  - red interna sin salida a internet, que solo comparte con el worker y la web; no ve la base ni Valkey;
  - sistema de archivos de solo lectura, con `/tmp` en memoria;
  - usuario sin privilegios, sin capacidades y con `no-new-privileges`;
  - tope de 1.5 GB de memoria, 1.5 CPU y 256 procesos;
  - dos archivos a la vez; con más, responde 503 y el worker reintenta.
- **Word se convierte a PDF** con LibreOffice y se lee como PDF: páginas y coordenadas como las de lo impreso. Las cajas se refieren a ese PDF, así que el visor muestra esa misma conversión ([ADR 0022](0022-visor-de-pagina.md)).
- **OCR solo en páginas casi sin texto** (menos de 20 caracteres visibles). La página se dibuja en gris a 300 ppp y Tesseract devuelve cada palabra con su posición; se agrupan por línea.
- **Fallas:** un archivo dañado o una conversión que pasa de su tiempo falla con su causa. Un extractor caído, ocupado o que corta la respuesta es una falla transitoria y se reintenta.
- **Sin `EXTRACTOR_URL`** (plan gratuito y pruebas), el worker extrae en su propio proceso y la web cuenta las páginas con pdfium. Ahí Word se lee como texto en una sola página, sin coordenadas, y las páginas escaneadas quedan marcadas para OCR, sin leerse.

## Alternativas

- **Instalarlos en la imagen de la aplicación:** sin aislamiento, y la imagen crece unos 500 MB.
- **Procesos con `seccomp` o `nsjail` dentro del worker:** más fino, pero más difícil de mantener y de probar en Windows.
- **Un servicio de OCR externo:** los documentos saldrían de la empresa y tendría costo.

## Consecuencias

- La imagen del extractor pesa unos 1.1 GB y es la única con estas herramientas.
- Sus pruebas corren en su propia imagen: `docker compose --profile test run --rm extractor-tests`, y en un trabajo aparte de CI.
- En el plan gratuito no hay OCR ni páginas reales de Word; se documenta como limitación.
- Las colas separadas para el OCR quedan pendientes: hoy un OCR largo ocupa uno de los dos lugares del worker.
