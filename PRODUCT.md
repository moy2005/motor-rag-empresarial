# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Django 5.2 con plantillas, HTMX, django-cotton y CSS propio con tokens (ADR 0012). Sin React ni Node: decisión de la persona dueña del proyecto (ADR 0005). Publicación en Render; IA en Cloudflare Workers AI.

## Users

Empleados de una organización con varios departamentos. El producto no se enfoca en un giro: sirve igual a una empresa mediana, un despacho legal, una escuela o una clínica.

| Usuario | Situación | Trabajo |
|---|---|---|
| Lector | En medio de su trabajo, con una duda concreta | Obtener una respuesta confiable y comprobar de qué página salió |
| Editor | Mantiene la documentación de su área | Subir y versionar documentos, y saber si se procesaron bien |
| Responsable de área | Decide quién ve qué en su departamento | Gestionar miembros y accesos, y detectar qué documentación falta |
| Administrador | Opera la plataforma | Invitar personas, crear departamentos y vigilar el servicio, sin leer contenido |
| Auditor | Revisión o cumplimiento | Saber quién vio, subió, compartió o eliminó un documento |

Uso principal en computadora, donde se lee la respuesta junto al documento. El teléfono es secundario, para consultas rápidas.

## Product Purpose

Que las personas encuentren respuestas en los documentos internos de su organización preguntando con sus propias palabras, sin exponer documentos a quien no debe verlos. Éxito: la persona confía en la respuesta porque puede comprobarla en segundos, y el sistema dice "no encontré" antes que inventar.

## Positioning

Cada afirmación lleva a la página exacta y al pasaje resaltado de donde salió, y solo usa documentos que esa persona tiene permiso de leer en ese momento. Dos personas que preguntan lo mismo pueden recibir respuestas distintas, y ninguna se entera de lo que no puede ver.

## Operating Context

- Documentos: PDF, Word y Markdown. Reglamentos, contratos, manuales, protocolos, políticas.
- Permisos por departamento: cada documento es de toda la organización, de un departamento o restringido a personas concretas. Los roles se asignan por departamento.
- Las respuestas llegan escritas en tiempo real; los documentos se procesan en segundo plano y muestran su avance.
- Mientras el alojamiento sea gratuito, la IA tiene una cuota diaria compartida que puede agotarse.

## Capabilities and Constraints

- Funciones de la versión 1: ver `PLAN.md`, sección 1.
- La interfaz se genera en el servidor. JavaScript propio mínimo (meta: menos de 150 líneas).
- Los PDF se muestran como imágenes por página con el resaltado en HTML; siempre hay una vista de texto equivalente.
- Interfaz y documentación en español; textos en catálogos de traducción.
- **Nombre visible: Docta** (elegido el 15/12/2026, en lugar de Glosa). "Motor RAG Empresarial" sigue siendo el nombre del proyecto y del repositorio. El nombre visible se define en un solo lugar (`PRODUCT_DISPLAY_NAME`). Falta revisar el registro de marcas (IMPI, clases 9 y 42) y registrar el dominio antes de usarlo en público. En México existe una plataforma de salud llamada Docta (docta.com.mx); es otra categoría, pero conviene confirmarlo en el IMPI.

## Brand Commitments

**Docta**: en latín, «sabia, instruida»; además empieza como «documento». El producto sabe lo que dicen los documentos de la organización y muestra la página que lo respalda. Logotipo: el nombre en minúsculas subrayado con marcatextos; icono: una «d» sobre un cuadro chartreuse. Detalle en `DESIGN.md`.

## Evidence on Hand

No hay clientes, testimonios, métricas de uso ni documentos reales. Todo ejemplo usa documentos y organizaciones ficticias, presentados como tales. No inventar cifras de precisión ni casos de éxito.

## Product Principles

1. **Comprobable antes que convincente.** Una respuesta sin fuente visible vale menos que un "no encontré".
2. **El permiso es invisible para quien no lo tiene.** Nada en la interfaz revela que existe algo que no puedes ver.
3. **El estado siempre a la vista.** Procesando, sin evidencia, cuota agotada o fuente revocada se dicen con palabras claras y con qué hacer.
4. **Familiar para cualquier giro.** Nada de jerga técnica (RAG, embeddings, fragmentos) frente a lectores.
5. **La herramienta desaparece en la tarea.** El documento y la respuesta son el protagonista, no la interfaz.

## Accessibility & Inclusion

WCAG 2.2 AA. Flujo completo con teclado, vista de texto para cada página mostrada como imagen y streaming anunciado por bloques a lectores de pantalla. Personas de cualquier edad y nivel técnico.
