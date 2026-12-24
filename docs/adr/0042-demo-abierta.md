# 0042. Demo abierta con una cuenta temporal por visita

**Estado:** aceptada · **Fecha:** 2026-12-24

## Contexto

Docta se publica para que cualquiera la pruebe. Lo que hay que mostrar es que dos personas distintas obtienen respuestas distintas, y eso pide entrar con más de un rol. Pedir registro alejaría a casi todos, y una cuenta compartida por rol dejaría que cada quien viera las preguntas de los demás.

## Decisión

- **Un botón por rol, sin contraseña.** Cada visita recibe su propia cuenta, con sus propias conversaciones.
- **La cuenta solo lee.** Es miembro con rol de lectura en los departamentos de su rol. Los permisos de siempre deciden qué encuentra; la demo no tiene reglas de lectura aparte.
- **Una lista corta de lo que puede enviar** (preguntar, votar, cambiar de rol y salir). Todo lo demás se rechaza antes de llegar a su pantalla. Una pantalla nueva queda fuera hasta que se agregue, y una prueba recorre todas las rutas.
- **Dura 24 horas.** Después se borra con sus conversaciones y votos. Lo hace la web cuando llega otra visita, hasta dos por entrada. El worker no participa: sigue sin acceso a las cuentas (ADR 0015).
- **Topes:** visitas al día (200), entradas por dirección (20 por hora) y preguntas por visita (30, contando las respuestas redactadas). Se suman al límite diario de la IA. Todos se cuentan en la base, así que no se saltan con peticiones simultáneas.
- **Apagada por defecto** (`DEMO_ENABLED`). Al apagarla se cierran las visitas abiertas.
- **Los documentos son los de la evaluación** (`evals/`), ficticios. `cargar_corpus --demo` los carga con nombres de departamento limpios, y en producción solo funciona con la demo encendida.

## Alternativas

- **Una cuenta compartida por rol:** más simple, pero expone las preguntas de un visitante a otro.
- **Sesión anónima, sin cuenta:** habría que cambiar los permisos y la seguridad por filas de la base, que parten de una persona. Es el código que menos conviene tocar.
- **Botones para administrar o auditar:** esas pantallas muestran direcciones IP y correos de otras personas. Se enseñan en el video.
- **Borrar desde el worker:** obligaría a darle acceso a las cuentas, y es el proceso que abre documentos ajenos.

## Consecuencias

- Las visitas no salen en las listas de personas ni de miembros. Cada entrada sí queda en la bitácora, con su rol y su dirección IP, y eso no se borra a las 24 horas.
- Si nadie entra, una visita vencida sigue guardada hasta la siguiente, aunque ya no se puede usar.
- Quien comparte dirección IP con muchos otros (una escuela, por ejemplo) puede toparse con el límite por hora.
- Alguien insistente puede gastar la IA del día para todos. Docta sigue contestando con las frases de los documentos, sin redactar.
- La demo nunca debe convivir con documentos reales: cualquiera lee los que son de toda la organización.
