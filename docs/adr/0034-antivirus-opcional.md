# 0034. Antivirus opcional con ClamAV

**Estado:** aceptada · **Fecha:** 2026-12-21

## Contexto

El plan pide revisar con antivirus cada archivo subido (PLAN, sección de ingesta). La validación ya cubre el tipo real, el tamaño, el cifrado y las bombas ZIP, y el extractor abre los archivos aislado (ADR 0017). Faltaba detectar malware conocido. Así no queda guardado para que otra persona lo descargue.

ClamAV es libre y gratuito, pero pide de 1 a 2 GB de memoria para sus firmas. No cabe en el plan gratuito de Render (512 MB), y el presupuesto es de $0.

## Decisión

- **Opcional.** Un servicio `clamav` en el perfil `antivirus` de Docker, con la imagen oficial `clamav/clamav`, que actualiza sus firmas sola. La web lo usa solo si `CLAMAV_ADDRESS` tiene valor.
- **Revisa antes de guardar.** El orden es: validar el archivo, revisar la cuota, pasar por el antivirus y guardar. Cuentan los documentos nuevos y las versiones.
- **Nunca da por limpio lo que no revisó.** Si está configurado y no responde, tarda más de 2 minutos o contesta un error, el archivo no se guarda. La persona ve que lo intente más tarde (503).
- **Sin dependencias nuevas.** Docta habla con clamd por TCP con su protocolo `INSTREAM`, en unas 40 líneas. No se monta ninguna carpeta compartida: el archivo viaja por la red interna de Docker.
- **Sin bitácora.** La subida rechazada deshace su transacción, así que el aviso va al log (`antivirus_found`, con la firma), no a la bitácora.
- **En línea, sin antivirus.** El riesgo se acepta y queda en el modelo de amenazas. Los archivos solo pueden subirlos editores y responsables, ya autenticados.

## Alternativas

- **Una biblioteca cliente (`clamd`, `pyclamd`):** sin mantenimiento reciente, y el protocolo es muy corto.
- **Un servicio de análisis en la nube (VirusTotal y similares):** mandaría documentos internos a un tercero. Sus planes gratuitos prohíben el uso comercial.
- **Dejar pasar el archivo si el antivirus no responde:** un atacante que lo tumbe podría subir lo que quiera.

## Consecuencias

- Con el perfil encendido, el equipo de desarrollo usa cerca de 1 GB más de memoria, y hasta el doble mientras ClamAV recarga sus firmas.
- Un archivo de 50 MB tarda de 2 a 6 segundos en revisarse (medido el 2026-12-21 con ClamAV 1.5). La cadena EICAR se detecta sola y dentro de un ZIP.
- clamd tiene límites propios: lo que hay dentro de un archivo comprimido más allá de ellos no se revisa, y aun así contesta que está limpio. La validación de bombas ZIP y el extractor aislado siguen siendo necesarios.
- `clamd` acepta hasta 100 MB por archivo por omisión, más que el tope de subida (50 MB). Si alguien sube `LIBRARY_MAX_UPLOAD_MB` por encima de 100, clamd rechazará los archivos grandes y Docta no los guardará.
- Las pruebas usan un clamd simulado, con una marca inventada en lugar de la cadena EICAR, que el antivirus del equipo pondría en cuarentena.
