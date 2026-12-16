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

  // Subida con progreso. Sin JavaScript, el formulario se envía igual, sin barra.
  const mb = (n) => `${(n / 1048576).toLocaleString("es-MX", { maximumFractionDigits: 1 })} MB`;
  document.addEventListener("submit", (event) => {
    const form = event.target.closest("form[data-upload]");
    const file = form?.querySelector("input[type=file]")?.files[0];
    if (!form || !file || !window.FormData) return;
    event.preventDefault();
    const $ = (name) => form.querySelector(`[data-upload-${name}]`);
    const error = $("error");
    const show = (message) => { error.textContent = message; error.hidden = !message; };
    if (file.size > Number(form.dataset.maxBytes)) {
      return show(`El archivo pesa ${mb(file.size)}; el máximo es ${mb(Number(form.dataset.maxBytes))}.`);
    }
    show("");
    const bar = $("bar"), percent = $("percent"), status = $("status"), detail = $("detail");
    const busy = (on) => {
      $("panel").hidden = !on; $("cancel").hidden = !on; if ($("back")) $("back").hidden = on;
      $("submit").disabled = on; $("submit").setAttribute("aria-busy", String(on));
    };
    $("name").textContent = file.name;
    bar.value = 0; percent.textContent = "0 %"; status.textContent = "Subiendo…"; detail.textContent = "";
    busy(true);
    const xhr = new XMLHttpRequest();
    const started = performance.now();
    xhr.upload.addEventListener("progress", (e) => {
      if (!e.lengthComputable) return;
      const p = Math.min(100, Math.floor((e.loaded / e.total) * 100));
      bar.value = p; percent.textContent = `${p}\u202f%`;
      const rate = e.loaded / ((performance.now() - started) / 1000 || 1);
      const left = Math.ceil((e.total - e.loaded) / (rate || 1));
      detail.textContent = `${mb(e.loaded)} de ${mb(e.total)}${p < 100 && left > 1 ? ` · quedan unos ${left} s` : ""}`;
    });
    xhr.upload.addEventListener("load", () => {
      bar.removeAttribute("value"); percent.textContent = "";
      status.textContent = "Revisando el archivo…"; detail.textContent = mb(file.size);
    });
    xhr.addEventListener("load", () => {
      const next = xhr.getResponseHeader("HX-Redirect");
      if (next) return location.assign(next);
      // Error de validación: la página trae el formulario con el mensaje.
      const page = new DOMParser().parseFromString(xhr.responseText, "text/html").querySelector("main");
      if (page) { document.querySelector("main").replaceWith(page); page.querySelector("[aria-invalid=true]")?.focus(); }
      else { busy(false); show("No se pudo subir el archivo. Inténtalo de nuevo."); }
    });
    const fail = (message) => () => { busy(false); show(message); };
    xhr.addEventListener("error", fail("Se perdió la conexión. Revisa tu red e inténtalo de nuevo."));
    xhr.addEventListener("abort", fail("Cancelaste la subida."));
    $("cancel").onclick = () => xhr.abort();
    xhr.open("POST", form.action || location.href);
    xhr.setRequestHeader("HX-Request", "true");
    xhr.send(new FormData(form));
  });

  document.addEventListener("DOMContentLoaded", () => {
    syncToggles();
    syncCites();
  });
})();
