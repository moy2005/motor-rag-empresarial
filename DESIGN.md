# Sistema de diseño

Cómo se ve y se comporta la interfaz. El producto está en `PRODUCT.md`; la decisión de usar CSS propio, en `docs/adr/0012-estilos-css-propio.md`.

Para ver todos los componentes y estados: con `DEBUG` activo, abrir `/dev/prototipo/catalogo/`. El prototipo navegable de Chat, Biblioteca y Documento vive en `/dev/prototipo/`.

## Dirección: gaceta institucional, versión clara

Cada respuesta se lee como un extracto oficial que se comprueba en un clic: documento, página y pasaje marcado.

- Papel claro, tinta y filetes finos en lugar de tarjetas y sombras. Un doble filete bajo la marca y la cabecera del visor.
- Barra lateral grafito: separa la navegación del trabajo sin competir con él.
- **El chartreuse significa evidencia y nada más.** Solo aparece en el pasaje marcado, en la fuente abierta y en las citas del tema oscuro.
- Textos en frase normal. Nada de mayúsculas condensadas ni de códigos internos en primer plano: primero el título del documento, después "Página 14 · Artículo 14 · Recursos Humanos".

## Archivos

| Archivo | Contenido |
|---|---|
| `ui/static/css/main.css` | Orden de capas: `tokens, base, layout, components, screens` |
| `ui/static/css/tokens.css` | **Único lugar con valores de color**, tamaños, espacios y tiempos |
| `ui/static/css/base.css` | Letra, reinicio, foco, enlace "Saltar al contenido" |
| `ui/static/css/layout.css` | Estructura: barra lateral, barra superior en pantallas estrechas, visor |
| `ui/static/css/components.css` | Componentes reutilizables |
| `ui/static/css/screens.css` | Reglas propias de cada pantalla |
| `ui/templates/cotton/` | Componentes de plantilla (`<c-button>`, `<c-source>`…) |
| `ui/static/js/app.js` | Único JavaScript propio: tema, cita activa y visor en pantallas estrechas (menos de 150 líneas) |

Sin compilación: CSS nativo con `@layer`, anidamiento y `light-dark()`. HTMX 2.0.11 y la letra Onest están dentro del proyecto, sin CDN.

## Marca: Docta

*Docta* es «sabia, instruida» en latín y empieza como «documento». Elegida el 15/12/2026 en lugar de Glosa, que ya usa otro software de IA en México. Falta revisar el registro de marcas (IMPI, clases 9 y 42) y registrar el dominio antes de usarla en público.

- **Logotipo:** el nombre en minúsculas, Onest 800, subrayado con una franja de marcatextos (clase `.logo`). Es un subrayado real: si una letra bajara de la línea, el navegador lo cortaría a su alrededor para que se siga leyendo en el tema oscuro. Se escribe como texto, no como imagen, así que se ve nítido y se puede leer en voz alta.
- **Icono:** una «d» dibujada a mano sobre un cuadro chartreuse, dentro de un cuadro grafito (`ui/static/brand/`).
  - `docta-icono.svg`: pestaña del navegador.
  - `docta-icono-apple-180.png`: pantalla de inicio de iPhone y iPad.
  - `docta-icono-192.png`, `docta-icono-512.png` y `docta-icono-maskable-512.png`: Android e instalación como app (`docta.webmanifest`).
- **Color:** el subrayado usa `--color-brand` (sobre papel u oscuro) y `--color-brand-on-rail` (sobre la barra grafito). Es la única excepción a la regla de que el chartreuse significa evidencia.
- **Portada:** la página de inicio de sesión. A la izquierda, el logotipo grande, el lema y un ejemplo de pasaje marcado; a la derecha, el formulario. Sin pantalla de bienvenida que haga esperar: al cargar, la palabra aparece de izquierda a derecha (720 ms) y después el marcatextos se dibuja debajo (480 ms). El formulario funciona desde el primer instante y, con "reducir movimiento", el logo aparece quieto. Es la única animación de marca y solo vive en la portada.
- **Lema:** "Respuestas de los documentos de tu organización, con la página que las respalda."
- Los PNG se generan desde el SVG; si el icono cambia, hay que volver a generarlos.

## Color

Cada color es un par claro/oscuro con `light-dark()`. El tema sigue al del sistema hasta que la persona elige uno (se guarda en el navegador y se aplica con `data-theme` en `<html>`). El oscuro se compone aparte; no es una inversión.

| Token | Uso | Claro | Oscuro |
|---|---|---|---|
| `--color-rail` | Barra lateral y barra superior | `#151515` | `#0A0A0A` |
| `--color-on-rail` / `--color-on-rail-2` | Texto en la barra | `#F2F2EE` / `#ADADA6` | `#EDEDE8` / `#A3A39C` |
| `--color-canvas` | Fondo de la página (papel) | `#F4F4F0` | `#121212` |
| `--color-surface` | Hojas, visor, tablas | `#FFFFFF` | `#1A1A1A` |
| `--color-panel` | Zonas secundarias | `#EBEBE5` | `#222222` |
| `--color-line` | Filetes | `#D6D6CE` | `#353535` |
| `--color-control` | Bordes de campos y casillas | `#85857D` | `#7C7C76` |
| `--color-ink` / `--color-ink-2` | Texto principal y secundario | `#151515` / `#57574F` | `#EDEDE8` / `#A8A8A0` |
| `--color-accent` | Citas y botón principal | `#151515` | `#E3F56C` |
| `--color-evidence` | Marcatextos del pasaje y fuente abierta | `#E6F57A` | `#4A5212` |
| `--color-evidence-rule` | Subrayado del pasaje | `#5E6B00` | `#E3F56C` |
| `--color-page` / `--color-page-mark` | Imagen de una página y su marca: papel en los dos temas | `#FFFFFF` / `#E6F57A` | `#FFFFFF` / `#E6F57A` |
| `--color-ok` / `warn` / `err` / `info` | Estados | `#2A6B3B` / `#8F4A00` / `#A8261F` / `#285F6E` | `#7FC491` / `#E9A660` / `#F2958C` / `#86C3D1` |

Reglas:

- Ningún valor de color fuera de `tokens.css`. Lo comprueba `tests/unit/test_design_tokens.py`, que también mide el contraste AA de cada texto sobre cada fondo, en los dos temas.
- Un estado nunca depende solo del color: siempre lleva icono y texto ("Listo", "Procesando 62 %", "No se pudo procesar").

## Letra

**Onest** (licencia OFL, `ui/static/fonts/`) para toda la interfaz y la lectura. Números tabulares en folios, fechas y tablas (`.num`).

| Token | Tamaño | Uso |
|---|---|---|
| `--text-xs` | 12 px | Avisos al pie, metadatos muy secundarios |
| `--text-sm` | 14 px | Etiquetas, tablas, datos de una fuente |
| `--text-md` | 16 px | Interfaz general |
| `--text-lg` | 17 px | Respuestas, con un máximo de 62 caracteres por línea (`--measure-answer`) |
| `--text-xl` | 22 px | Títulos de sección |
| `--text-2xl` | 28 px | La pregunta y los títulos de página |

## Espacio, forma y movimiento

- Espaciado en base 4: `--space-1` (4 px) a `--space-12` (48 px).
- Radios: 6 px en controles (`--radius-control`) y 8 px en paneles (`--radius-panel`).
- Sombras solo en lo que flota (menús, visor deslizante): `--shadow-float`.
- Altura mínima de controles: 40 px (`--control-height`).
- Movimiento de 150 y 220 ms con `--ease-out`, solo para comunicar un cambio. El marcatextos se dibuja en 480 ms. Con `prefers-reduced-motion`, todos los tiempos pasan a 0.

## Estructura de pantalla

- **≥ 1200 px:** barra lateral de 248 px, contenido al centro y, en el chat, el visor fijo de 560 px a la derecha. La página nunca se desplaza completa: cada columna tiene su propio desplazamiento.
- **Barra lateral en tres partes:** arriba, fija, la marca, "Nueva pregunta" y la navegación; en medio, el historial ("Recientes"), que se desplaza solo; abajo, fija, la cuota y el menú de la persona (tema oscuro y "Salir"). Un historial largo nunca empuja el pie fuera de la pantalla.
- **< 1200 px:** la barra lateral se vuelve barra superior con un botón "Menú". El visor se abre como hoja deslizante al activar una cita y se cierra con Escape o con su botón.
- **375 px:** una columna; las tablas se desplazan dentro de su contenedor, nunca la página.

## Componentes

| Componente | Uso | Estados |
|---|---|---|
| `<c-button>` | Acciones. Variantes: principal, discreta, peligro, pequeña, solo icono | normal, hover, foco, deshabilitado, ocupado (`aria-busy`, con indicador giratorio) |
| `<c-field>` / `<c-select>` | Campos con etiqueta visible, ayuda y error | normal, foco, error (`aria-invalid` y mensaje enlazado), deshabilitado |
| `<c-status>` | Estado de un documento o proceso | ok, aviso, error, información, en curso |
| `<c-notice>` | Mensaje dentro de la página | información, aviso, error |
| `<c-source>` | Fila de una fuente bajo la respuesta | normal ("Ver página"), abierta, revisada, acceso retirado |
| `{% cite %}` | Número de cita dentro del texto. Abre la página en el visor con HTMX | normal, actual (`aria-current`) |
| `<c-meter>` | Cuota de preguntas del día, con `<meter>` nativo | normal, baja, agotada |
| `<c-vote>` | «¿Te sirvió?»: pregunta y dos botones, dentro de un formulario | sin elegir, elegido (`aria-pressed` y borde doble) |
| `<c-tag>` | Visibilidad u otras etiquetas | — |
| `<c-empty>` | Pantalla o lista vacía con la siguiente acción | — |
| `<c-icon>` | Iconos SVG propios, un solo grosor de trazo | — |

## Textos

- Español, en frase normal, dirigidos a la persona ("Te quedan 38 preguntas hoy", "Se renuevan a las 18:00").
- Un error dice qué pasó y qué hacer ("El PDF está protegido con contraseña. Quítala y vuelve a subirlo").
- Los datos de ejemplo son ficticios y la pantalla lo dice.

## Accesibilidad (WCAG 2.2 AA)

- Contraste AA comprobado por prueba automática en los dos temas.
- Todo se usa con teclado: enlace "Saltar al contenido", foco visible, Escape cierra el visor y el foco vuelve a la cita.
- Las pantallas reales se revisan solas en CI con datos extremos (`tests/e2e/test_extremes.py`): 1440, 768, 375 y 320 px, claro y oscuro. Última revisión: 23/12/2026, 29 pantallas sin problemas.
- Una palabra más larga que su lugar se parte (`overflow-wrap: anywhere` en `body`). En tablas, cada celda tiene un ancho mínimo para que solo se partan las largas; si no cabe, la tabla se desplaza dentro de `.table-wrap`, que lleva `tabindex="0"`, `role="group"` y nombre cuando no tiene controles dentro.
- Revisión con axe-core 4.14.1 (`tests/a11y/`, servido en `/dev/prototipo/axe.js` solo en desarrollo). Última revisión: 14/12/2026, sin problemas en Chat (todos sus estados), Biblioteca, Documento (todas sus pestañas) y Catálogo, en claro, oscuro, 1440, 768 y 375 px.
- Para repetirla, en la consola del navegador de cualquier pantalla del prototipo:

```js
await new Promise(r => { const s = document.createElement("script"); s.src = "/dev/prototipo/axe.js"; s.onload = r; document.head.append(s); });
(await axe.run()).violations
```
