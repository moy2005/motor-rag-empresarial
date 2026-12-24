# 0014. Biblioteca: almacenamiento y validación de archivos

**Estado:** aceptada; completada por el [ADR 0040](0040-documentos-en-cloudinary.md) · **Fecha:** 2026-12-15

## Contexto

La fase 4 guarda archivos que después se leen con permisos. El plan proponía disco local en desarrollo y la base de datos en línea, con un tope de tamaño, porque Render borra su disco al dormirse. La base gratuita de Neon tiene 1 GB para todo, así que guardar ahí los archivos la llenaría pronto.

## Decisión

- **Un puerto, `FileStorage`**, con cuatro operaciones: guardar, abrir, comprobar y borrar. El dominio y los casos de uso no saben dónde vive el archivo.
- **En desarrollo, disco local** (`LIBRARY_STORAGE_DIR`, fuera de Git). Cada archivo se nombra por su SHA-256: el mismo contenido se guarda una vez aunque lo suban varios departamentos. Nunca se avisa de esa coincidencia, porque revelaría que otro departamento tiene el archivo.
- **En línea, Cloudinary** con un adaptador que se agrega en la fase 10. Los archivos se suben como `raw` con entrega `authenticated`: no hay URL pública. El servidor los descarga y los entrega después de comprobar el permiso. Las credenciales viven solo en `.env` o en las variables de Render.
- **Validación por contenido, nunca por la extensión.** Se comprueban la firma real (PDF, ZIP de Word o texto UTF-8), que coincida con la extensión, el tamaño, el cifrado, las páginas del PDF (con `pypdfium2`, ADR 0004) y las bombas ZIP en DOCX (número de entradas, tamaño expandido y proporción de compresión).
- **El límite de tamaño se aplica mientras llegan los datos**, con un receptor de subidas de Django: lo que excede no se escribe en disco.
- **Antivirus en la fase 9.** ClamAV necesita cerca de 1.5 GB de memoria y no cabe en el alojamiento gratuito. Queda como un paso más de la validación.

## Alternativas

- **Archivos en PostgreSQL:** simple y con respaldos junto con los datos, pero consume la cuota de 1 GB de Neon.
- **Cloudflare R2:** 10 GB gratis, pero pide registrar un medio de pago, y la persona ya tiene una cuenta de Cloudinary.
- **python-magic para detectar el tipo:** depende de `libmagic` del sistema. Tres firmas cubren los formatos aceptados.

## Consecuencias

- Cloudinary gratuito, revisado el 15/12/2026: 25 créditos al mes (1 crédito = 1 GB guardado o 1 GB transferido) y **10 MB por archivo `raw`**. En línea, con el plan gratuito, `LIBRARY_MAX_UPLOAD_MB` debe ser 10 o menos; un plan de pago o otro almacén permiten más. En local el límite es 50 MB.
- Cloudinary bloquea por omisión la entrega de PDF en cuentas gratuitas. No afecta, porque el servidor lee el archivo con la API y nunca lo entrega por una URL de Cloudinary.
- Mientras se use el plan gratuito, solo documentos ficticios o no confidenciales, como ya indica el plan.
- Un archivo puede quedar en el almacén sin fila en la base si la transacción falla después de guardarlo. La purga de la fase 4 los limpia.
