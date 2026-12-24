# 0038. Respaldos locales, cifrados y ensayados

**Estado:** aceptada · **Fecha:** 2026-12-22

## Contexto

Los datos viven en un volumen de Docker y los documentos en una carpeta: un disco dañado, un `docker compose down -v` o un error los borra. El plan pide respaldos automáticos y una restauración probada y cronometrada, con $0. Esta decisión cubre la instalación local; los respaldos de la versión en línea se hacen en la fase 10 con GitHub Actions.

## Decisión

- **Un servicio `respaldos` con la imagen de PostgreSQL que ya se usa.** Trae `pg_dump` de la misma versión, `tar` y `gpg`. No agrega dependencias ni toca la aplicación: es un script, `infra/respaldos/respaldos.sh`.
- **Cada respaldo es una carpeta con dos archivos cifrados:** la base y los documentos. Se cifran al vuelo con `gpg` (AES-256): nada pasa por el disco sin cifrar. Se abren con herramientas comunes, aunque Docta ya no exista.
- **La clave es `BACKUP_KEY`, en `.env`.** Sin ella no se respalda: nunca se guarda una copia sin cifrar. La pantalla lo dice.
- **Se comprueba antes de darlo por bueno.** Se descifra completo, se lee toda la base y se recalcula la huella SHA-256 de cada documento. Solo entonces recibe su nombre definitivo y se borran los viejos. Si algo falla, los anteriores se quedan.
- **Una vez al día, a las 3:00.** Si la computadora estaba apagada, se hace al encender. Una falla se reintenta cada hora.
- **Se conservan 7 días y 4 semanas.** Se cuentan los días que tienen respaldo, no las fechas: un mes con la computadora apagada no borra nada.
- **Siempre queda 1 GB libre.** Si no alcanza, no se respalda y se avisa.
- **Restaurar no destruye nada.** Se llena una base nueva y al final se intercambian los nombres; la anterior se conserva. Los documentos solo se agregan o se reponen. Se niega si Docta está en uso.
- **Las sesiones no se respaldan.** Al restaurar, todos entran de nuevo: no revive una sesión que alguien ya había cerrado.
- **Operación avisa** si el último falló o tiene más de 36 horas. La web solo lee ese resultado, no la carpeta de los respaldos.

## Alternativas

- **pgBackRest, WAL-G o restic:** permiten recuperar un minuto exacto o guardar solo los cambios, pero suman un programa y otra imagen. Con este tamaño no compensa.
- **Cifrar con una llave pública:** el servidor no podría abrir sus respaldos, pero tampoco comprobarlos.
- **Copiar el volumen de PostgreSQL:** exige apagar la base y solo sirve para la misma versión.
- **Guardar solo los documentos nuevos:** ahorra espacio, pero borrar los viejos y las bajas de documentos se complica. Conviene revisarlo si la biblioteca pasa de unos GB.

## Consecuencias

- Se puede perder hasta un día de cambios.
- Un documento eliminado sigue en los respaldos hasta que se borran, unas 4 semanas después. Si se restaura uno, hay que volver a eliminarlo; lo vencido por plazo se elimina solo.
- Si se pierde la clave, los respaldos no se pueden abrir. Al cambiarla, los anteriores siguen pidiendo la suya.
- Por omisión quedan en el mismo disco. Eso protege de errores, no de un disco dañado: hay que copiarlos a otro.
- El ensayo encontró dos fallas que ya se corrigieron: la base decía estar lista antes de tiempo en una instalación nueva, y los documentos volvían sin permiso de lectura para la aplicación.
