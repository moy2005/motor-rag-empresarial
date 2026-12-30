# Demo abierta

Permite entrar a Docta sin cuenta, con un botón por rol, para comparar qué encuentra cada uno. Las razones están en el [ADR 0042](../adr/0042-demo-abierta.md).

> No la enciendas en una instalación con documentos reales. Cualquiera puede entrar y leer los que son de toda la organización.

## Encenderla

1. Agrega `DEMO_ENABLED=true` a las variables de entorno y reinicia la web.
2. Carga la empresa ficticia, una sola vez:

   ```powershell
   docker compose exec web python manage.py cargar_corpus --demo
   ```

3. Espera a que los 40 documentos queden preparados. Se ve en «Operación», con una cuenta que administra.
4. Abre `/entrar/`: deben aparecer los cuatro botones.

En línea, se carga desde tu computadora: [publicar.md](publicar.md).

Si ya habías cargado `cargar_corpus` sin `--demo`, los botones funcionan igual; solo cambia que los departamentos dicen «(eval)».

## Roles

| Botón | Qué lee, además de lo que es de toda la organización |
|---|---|
| Lectora de Recursos Humanos | Lo interno de Recursos Humanos |
| Lector de Finanzas | Lo interno de Finanzas |
| Lectora de Operaciones | Lo interno de Operaciones |
| Persona sin departamento | Nada más |

Ninguno abre los documentos restringidos.

## Límites

| Variable | Por defecto | Qué limita |
|---|---|---|
| `DEMO_DAILY_VISITS` | 200 | Entradas en 24 horas, entre todos |
| `DEMO_QUESTIONS` | 30 | Preguntas, búsquedas y respuestas redactadas de cada visita |

Además, cada dirección IP entra hasta 20 veces por hora, y las respuestas escritas respetan los topes diarios de la IA.

## Apagarla

Quita `DEMO_ENABLED` o ponla en `false` y reinicia la web. Las visitas abiertas se cierran en su siguiente clic. Los documentos ficticios se quedan.
