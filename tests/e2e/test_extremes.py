"""Cada pantalla con datos extremos, en celular, tableta y escritorio (PLAN, fase 9).

En todas: nada obliga a mover la pantalla de lado, ningún texto se sale de su caja ni se corta,
y axe no encuentra fallas de WCAG 2.2 AA, con el tema claro y con el oscuro.

Para guardar una foto de cada pantalla en var/pantallas:
docker compose --profile test run --rm -e PANTALLAS=var/pantallas e2e
"""

import os
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from tests.e2e.conftest import Visit
from tests.e2e.extremes import ADMIN, NEWCOMER, give_back_the_quota, seed, unbroken

PHOTOS = Path(os.environ["PANTALLAS"]) if os.environ.get("PANTALLAS") else None
# 320 px es un escritorio con el texto al 400 % (WCAG 1.4.10).
SIZES = ((1440, 900, "light"), (1440, 900, "dark"), (768, 1024, "light"), (375, 812, "dark"))
NARROW = (320, 640)

# Texto fuera de su caja o de la pantalla, y texto cortado sin puntos suspensivos.
SPILLS = """() => {
  const out = new Set(), wide = document.documentElement.clientWidth;
  const name = (el) => {
    const id = el.id && !/[0-9a-f]{8}-/.test(el.id) ? `#${el.id}` : '';
    const classes = [...el.classList].map((c) => `.${c}`).join('');
    return `${el.tagName.toLowerCase()}${id}${classes} «${el.textContent.trim().slice(0, 30)}»`;
  };
  // El antepasado más cercano (o el mismo elemento) que cumple.
  const up = (el, test) => {
    for (let e = el; e; e = e.parentElement) if (test(getComputedStyle(e), e)) return e;
    return null;
  };
  const hidden = (s, e) => s.clipPath !== 'none' || (e.offsetWidth <= 1 && s.overflow === 'hidden');
  const shortened = (s) => s.textOverflow === 'ellipsis' || s.webkitLineClamp !== 'none';
  const block = (s) => !s.display.startsWith('inline') && s.display !== 'contents';
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode, el = node.parentElement;
    if (!node.data.trim() || el.closest('script, style, template, option, datalist, svg')) continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    const rect = range.getBoundingClientRect();
    if (rect.width < 1 || !el.checkVisibility({ visibilityProperty: true })) continue;
    if (up(el, hidden) || up(el, shortened)) continue;
    const box = up(el, block).getBoundingClientRect();
    // Una palabra corta partida en dos renglones: su columna quedó demasiado angosta.
    for (const { 0: word, index } of node.data.matchAll(/(?<!\\S)[a-záéíóúñü]{2,14}(?!\\S)/gi)) {
      range.setStart(node, index);
      range.setEnd(node, index + word.length);
      if (range.getClientRects().length > 1) out.add(`palabra partida: ${word} en ${name(el)}`);
    }
    if (rect.right > box.right + 1.5 || rect.left < box.left - 1.5) out.add(`se sale: ${name(el)}`);
    // Lo primero que lo limita: si se puede desplazar, se alcanza a leer.
    const limit = up(el, (s, e) => s.overflowX !== 'visible' && e !== document.body);
    if (!limit || limit === document.documentElement) {
      if (rect.right > wide + 1) out.add(`fuera de la pantalla: ${name(el)}`);
    } else if (/hidden|clip/.test(getComputedStyle(limit).overflowX)) {
      const edge = limit.getBoundingClientRect();
      const lost = rect.right > edge.right + 1.5 || rect.bottom > edge.bottom + 3;
      if (lost) out.add(`cortado: ${name(el)}`);
    }
  }
  // Lo que ensancha la pantalla sin ser texto: campos, listas, imágenes.
  for (const el of document.querySelectorAll('body *')) {
    if (el.children.length || el.getBoundingClientRect().right <= wide + 1) continue;
    if (!el.checkVisibility({ visibilityProperty: true }) || up(el, hidden)) continue;
    const limit = up(el, (s, e) => s.overflowX !== 'visible' && e !== document.body && e !== el);
    if (!limit || limit === document.documentElement) out.add(`ensancha: ${name(el)}`);
  }
  const pen = document.createElement('canvas').getContext('2d');
  for (const el of document.querySelectorAll('select')) {
    const style = getComputedStyle(el), text = el.selectedOptions[0]?.text ?? '';
    if (text.length > 20 || !el.checkVisibility()) continue;
    pen.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
    const room = el.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
    if (pen.measureText(text).width > room + 4) out.add(`opción cortada: ${text}`);
  }
  return [...out];
}"""


@pytest.fixture(scope="module")
def places(site: str, django_db_blocker: Any) -> Iterator[dict[str, str]]:
    """Siembra en otro hilo: con Playwright abierto en este, Django no usa la base."""

    def work(task: Callable[[], Any]) -> Any:
        from django.db import connections

        with django_db_blocker.unblock():
            try:
                return task()
            finally:
                connections.close_all()

    with ThreadPoolExecutor(1) as other:
        yield other.submit(work, seed).result()
        other.submit(work, give_back_the_quota).result()


@pytest.fixture(scope="module")
def people(places: dict[str, str], chromium: Any, site: str) -> Iterator[dict[str, Visit]]:
    """Una sesión por persona para todo el recorrido; «» es quien no ha entrado."""
    visits, contexts = {}, []
    for name in (ADMIN, NEWCOMER, ""):
        context = chromium.new_context(locale="es-MX")
        context.set_default_timeout(20_000)
        contexts.append(context)
        visits[name] = Visit(context.new_page(), site)
        if name:
            visits[name].sign_in(name)
    yield visits
    for context in contexts:
        context.close()


SCREENS = [
    (ADMIN, "conversacion", "{conversation}"),
    (ADMIN, "cita", "{conversation}#cita"),
    (ADMIN, "preguntar", "/preguntar/"),
    (ADMIN, "buscar", "/buscar/?q=codigo+extremo+dias+habiles"),
    (ADMIN, "buscar-nada", "/buscar/?q=" + unbroken(300, "zxqw")),
    (ADMIN, "biblioteca", "/biblioteca/"),
    (ADMIN, "biblioteca-archivados", "/biblioteca/?archivados=1"),
    (ADMIN, "biblioteca-nada", "/biblioteca/?q=" + unbroken(100, "zxqw")),
    (ADMIN, "documento-leido", "{read}"),
    (ADMIN, "documento-enorme", "/biblioteca/{monster}/"),
    (ADMIN, "subir", "/biblioteca/subir/"),
    (ADMIN, "personas", "/gestion/personas/"),
    (ADMIN, "departamentos", "/gestion/departamentos/"),
    (ADMIN, "departamento", "/gestion/departamentos/{department}/"),
    (ADMIN, "bitacora", "/gestion/bitacora/"),
    (ADMIN, "uso", "/gestion/uso/?dias=90"),
    (ADMIN, "calidad", "/gestion/calidad/?dias=90"),
    (ADMIN, "operacion", "/gestion/operacion/?dias=90"),
    (ADMIN, "seguridad", "/cuenta/seguridad/"),
    (ADMIN, "dos-pasos", "/cuenta/verificacion/activar/"),
    (ADMIN, "contrasena", "/cuenta/contrasena/"),
    (NEWCOMER, "nueva-preguntar", "/preguntar/"),
    (NEWCOMER, "nueva-buscar", "/buscar/"),
    (NEWCOMER, "nueva-biblioteca", "/biblioteca/"),
    (NEWCOMER, "nueva-seguridad", "/cuenta/seguridad/"),
    (NEWCOMER, "no-existe", "/no-existe/"),
    ("", "entrar", "/entrar/"),
    ("", "recuperar", "/recuperar/"),
    ("", "enlace-vencido", "/invitacion/" + "x" * 43 + "/"),
]


@pytest.mark.parametrize(
    ("who", "name", "path"), SCREENS, ids=[f"{name}" for _, name, _ in SCREENS]
)
def test_nothing_breaks(
    people: dict[str, Visit], places: dict[str, str], who: str, name: str, path: str
) -> None:
    visit = people[who]
    page = visit.page
    visit.problems.clear()
    page.set_viewport_size({"width": 1440, "height": 900})
    address, _, cite = path.format(**places).partition("#")
    visit.go(address)
    if cite:
        page.locator("a.cite").first.click()
        page.locator("#visor[data-open]").wait_for()
    # Todo lo plegado, abierto: también se tiene que poder leer.
    page.evaluate("document.querySelectorAll('main details').forEach((d) => { d.open = true; })")
    broken: dict[str, list[str]] = {}  # qué falla → en qué tamaños
    for width, height, scheme in (*SIZES, (*NARROW, "light")):
        page.set_viewport_size({"width": width, "height": height})
        page.emulate_media(color_scheme=scheme, reduced_motion="reduce")
        found = page.evaluate(SPILLS)
        if page.evaluate("document.documentElement.scrollWidth") > width:
            found.append("hay que mover la pantalla de lado")
        if width != NARROW[0]:
            found += [f"axe {problem}" for problem in visit.accessibility_problems()]
        for problem in found:
            broken.setdefault(problem, []).append(f"{width} {scheme}")
        if PHOTOS:
            PHOTOS.mkdir(parents=True, exist_ok=True)
            photo = PHOTOS / f"{name}-{width}-{scheme}.png"
            with visit.tool():
                page.screenshot(path=photo, full_page=bool(os.environ.get("COMPLETAS")))
    report = "\n".join(f"{problem} ({', '.join(sizes)})" for problem, sizes in broken.items())
    assert not broken, f"\n{report}"
    expected = "404" if name in {"no-existe", "enlace-vencido"} else None
    assert [p for p in visit.problems if not (expected and expected in p)] == []
    assert visit.outside == []


@pytest.mark.parametrize("width", [320, 768])
def test_the_menu_works_with_the_keyboard(people: dict[str, Visit], width: int) -> None:
    visit = people[ADMIN]
    page = visit.page
    page.set_viewport_size({"width": width, "height": 640})
    visit.go("/biblioteca/")
    assert page.get_by_role("link", name="Bitácora").count() == 0
    menu = page.locator(".cuenta-menu")
    menu.locator("summary").focus()
    page.keyboard.press("Enter")
    assert menu.get_by_role("link").count() == 10
    current = menu.locator("[aria-current=page]")
    assert current.inner_text().strip() == "Biblioteca"
    assert page.evaluate(SPILLS) == []
    visit.check_fits()
    visit.check_accessibility()
    if PHOTOS:
        with visit.tool():
            page.screenshot(path=PHOTOS / f"menu-{width}.png")
    page.keyboard.press("Escape")
    assert menu.get_by_role("link").count() == 0
    menu.locator("summary").click()
    menu.get_by_role("link", name="Bitácora").click()
    page.wait_for_url("**/gestion/bitacora/")
