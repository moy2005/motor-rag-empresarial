# Qué pasa si se cae un servicio

Probado el 2026-12-22 en una copia aparte de Docta, apagando (`stop`) y congelando (`pause`) cada contenedor. «Congelado» es el peor caso: acepta la conexión y nunca contesta. Las decisiones están en el [ADR 0037](../adr/0037-caidas.md).

| Falla | Antes | Ahora | Qué ve la persona |
|---|---|---|---|
| Cloudflare no contesta o da error | Buscar y preguntar siguen por palabras y códigos | Igual | Un aviso. Antes faltaba en la primera pregunta de una conversación |
| Cloudflare congelado, buscar | 60 s | 4.4 s; después, menos de 1 s | El mismo aviso |
| Cloudflare congelado, preguntar | 121 s | 4.7 s; después, menos de 2 s | El mismo aviso |
| Cloudflare congelado, respuesta escrita | 91 s | De 18 a 22 s | «La IA no respondió». Las frases siguen ahí |
| Cuota del día agotada | Sigue por palabras y códigos | Igual | La hora en que se renueva. Antes, el chat decía «no respondió» |
| Valkey caído, subir un documento | Error 500 tras 21 s, aunque se guardó | 4.6 s; congelado, 1.3 s | El documento «en cola» |
| Valkey caído, reentrenar | Error 500 y «en curso» media hora | Avisa y no empieza | «El servicio de tareas no responde» |
| Valkey caído, buscar, preguntar y respuesta escrita | Funciona; la escrita se cortaba a los segundos | Funciona completa | Nada distinto |
| PostgreSQL caído | «Server Error (500)» | 4 s | «Docta no está disponible por ahora» y un código para soporte |
| PostgreSQL congelado | Espera sin límite | 5 s | Lo mismo |

Con los documentos en Cloudinary ([ADR 0040](../adr/0040-documentos-en-cloudinary.md)), si no responde:

| Qué se hacía | Qué pasa |
|---|---|
| Subir un documento | No se guarda nada y se avisa. Espera 20 s como máximo por paso |
| Descargar o abrir una página | Funciona si hay copia en el disco; si no, se avisa |
| Procesar un documento | Se reintenta solo |
| Eliminar un documento | Se elimina de Docta; el archivo se borra de Cloudinary después, solo |
| Buscar y preguntar | Funcionan: no leen los archivos |

Con el correo ([ADR 0041](../adr/0041-correo-por-brevo.md)):

| Falla | Qué pasa |
|---|---|
| Brevo no responde | El worker lo reintenta durante unos diez minutos. La persona no espera |
| Valkey caído, recuperar la contraseña | «El correo no pudo salir. Inténtalo en unos minutos», exista o no la cuenta |
| Valkey caído, invitar | No se guarda la invitación y se avisa |

Unos 4 s de los tiempos con un contenedor apagado son de Docker, que tarda en decir que ese nombre no existe.

## Al volver

- **PostgreSQL:** la siguiente petición ya funciona. No hay que reiniciar nada.
- **Valkey:** el worker se reconecta solo. Los documentos que quedaron en cola se vuelven a mandar en unos 10 minutos como máximo.
- **Cloudflare:** se vuelve a usar en 30 s como máximo.
- **Cuota:** se renueva a las 18:00 (hora del centro de México). Las versiones que fallaron por eso se reintentan en **Gestión → Operación**.

## Qué revisar

1. `/health/ready`: `error` significa que falta la base; `degraded`, que falta Valkey.
2. **Gestión → Operación**: si la cola y los workers responden, y los trabajos detenidos.
3. El código para soporte de la página de error es el `request_id` de los registros:

```powershell
docker compose logs web | Select-String "<código>"
```
