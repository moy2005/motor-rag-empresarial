// JavaScript propio de la interfaz. Meta: menos de 150 líneas en total (PLAN, sección 8).
(() => {
  const root = document.documentElement;

  // Tema: sigue al sistema hasta que la persona elige; se recuerda en este navegador.
  const saved = localStorage.getItem("tema");
  if (saved === "light" || saved === "dark") root.dataset.theme = saved;

  const isDark = () =>
    (root.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light")) === "dark";

  const syncToggles = () => {
    for (const b of document.querySelectorAll("[data-theme-toggle]")) b.setAttribute("aria-pressed", String(isDark()));
  };

  // Cita activa: marca en la respuesta las citas que apuntan a la fuente abierta en el visor.
  const syncCites = () => {
    const visor = document.getElementById("visor");
    const n = visor?.dataset.cite;
    for (const el of document.querySelectorAll("[data-cite]")) {
      if (el === visor) continue;
      if (n && el.dataset.cite === n) el.setAttribute("aria-current", "true");
      else el.removeAttribute("aria-current");
    }
  };

  let lastCite = null;
  let focusViewer = false;
  const narrow = () => matchMedia("(width < 75rem)").matches;

  // Menús desplegables (<details>): se cierran al hacer clic fuera o con Escape.
  const closeMenus = (except) => {
    for (const m of document.querySelectorAll("details.menu[open]")) if (m !== except) m.removeAttribute("open");
  };

  document.addEventListener("click", (event) => {
    closeMenus(event.target.closest("details.menu"));
    const toggle = event.target.closest("[data-theme-toggle]");
    if (toggle) {
      const next = isDark() ? "light" : "dark";
      root.dataset.theme = next;
      localStorage.setItem("tema", next);
      syncToggles();
      return;
    }
    const cite = event.target.closest("a[data-cite]");
    if (cite) {
      lastCite = cite;
      focusViewer = true;
    }
    if (event.target.closest("[data-visor-cerrar]")) {
      document.getElementById("visor")?.removeAttribute("data-open");
      lastCite?.focus();
    }
  });

  document.addEventListener("keydown", (event) => {
    const open = document.querySelector("details.menu[open]");
    if (event.key === "Escape" && open) {
      open.removeAttribute("open");
      open.querySelector("summary")?.focus();
      return;
    }
    const visor = document.getElementById("visor");
    if (event.key === "Escape" && visor?.hasAttribute("data-open") && narrow()) {
      visor.removeAttribute("data-open");
      lastCite?.focus();
    }
  });

  document.addEventListener("htmx:afterSwap", (event) => {
    syncCites();
    const visor = document.getElementById("visor");
    // En pantallas angostas el visor es una hoja: recibe el foco al abrirse.
    if (visor && focusViewer && narrow()) visor.focus();
    focusViewer = false;
  });

  document.addEventListener("DOMContentLoaded", () => {
    syncToggles();
    syncCites();
  });
})();
