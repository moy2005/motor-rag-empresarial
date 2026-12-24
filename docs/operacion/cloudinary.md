# Cloudinary: dónde viven los documentos en línea

En tu computadora los documentos se guardan en `media/biblioteca`. En línea viven en Cloudinary, porque Render borra su disco ([ADR 0040](../adr/0040-documentos-en-cloudinary.md)). El plan gratuito no pide tarjeta: 25 créditos cada 30 días (1 crédito = 1 GB guardado o transferido) y hasta 10 MB por archivo.

## Crear la cuenta y comprobarla

1. Entra a <https://cloudinary.com/users/register_free> y crea la cuenta. No registres ninguna tarjeta.
2. En el panel, abre **Settings → API Keys**. Copia el valor de `CLOUDINARY_URL`: tiene la forma `cloudinary://clave:secreto@nube`. Si muestra `<your_api_key>` y `<your_api_secret>`, cámbialos por los valores de esa misma página.
3. Abre el archivo `.env` del proyecto y agrega una línea, sin comillas ni espacios:

   ```
   CLOUDINARY_URL=cloudinary://clave:secreto@nube
   ```

4. Guarda y corre la comprobación:

   ```powershell
   docker compose run --rm --no-deps web python manage.py probar_cloudinary
   ```

Guarda un archivo ficticio, comprueba que no se abre sin firma, lo lee, lo borra y termina con «Cloudinary está listo». No toca tus documentos.

Esa línea es una contraseña: no se sube a GitHub ni se comparte en el chat. En tu computadora no hace falta nada más: sin `LIBRARY_STORAGE=cloudinary`, los documentos locales se siguen guardando en tu disco.

## En línea

El servicio necesita `LIBRARY_STORAGE=cloudinary` y `CLOUDINARY_URL`. Si dos ambientes comparten la cuenta, cada uno con su `CLOUDINARY_FOLDER`.

## Si se filtra la clave

En **Settings → API Keys**, genera una nueva, cámbiala donde se use y desactiva la anterior.
