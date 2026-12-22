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
    const n = document.getElementById("visor")?.dataset.cite;
    for (const el of document.querySelectorAll("[data-cite]:not(#visor)")) {
      if (n && el.dataset.cite === n) el.setAttribute("aria-current", "true");
      else el.removeAttribute("aria-current");
    }
  };

  let lastCite = null, focusViewer = false;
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
      event.preventDefault(); // sin JavaScript es un enlace a la conversación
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
    syncCites(); const visor = document.getElementById("visor");
    // Recibe el foco al abrirse como hoja, o si el botón que se usó ya no está (última página).
    const lost = event.detail.target?.id === "visor" && document.activeElement === document.body;
    if (visor && (lost || (focusViewer && narrow()))) visor.focus();
    focusViewer = false;
  });
  // Al terminar la respuesta escrita, «Detener» pasa a «Otra versión» sin perder el foco.
  let kept = ""; document.addEventListener("htmx:oobBeforeSwap", () => { kept = document.activeElement?.id; });
  document.addEventListener("htmx:oobAfterSwap", () => { if (kept && document.activeElement === document.body) document.getElementById(kept)?.focus({ preventScroll: true }); });
  // HTMX no muestra nada si la petición falla: sin esto, el botón parecería no hacer nada.
  for (const [name, why] of Object.entries({ beforeRequest: "", sendError: "red", timeout: "caida", responseError: "error" }))
    document.addEventListener(`htmx:${name}`, ({ detail }) => { const box = document.getElementById("aviso-falla"); if (box) box.textContent = box.dataset[detail.xhr?.status === 503 ? "caida" : why] || ""; });

  // Subida con progreso: un archivo por petición. Sin JavaScript se envía igual. `data-upload-many`: JSON.
  const mb = (n) => `${(n / 1048576).toLocaleString("es-MX", { maximumFractionDigits: 1 })} MB`;
  const finish = (ui, ok, text, url) => {
    Object.assign(ui.item.dataset, { state: ok ? "ok" : "err" }); ui.bar.value = ok ? 100 : 0;
    ui.percent.textContent = ui.detail.textContent = ""; ui.status.textContent = text;
    if (url) { const a = Object.assign(document.createElement("a"), { href: url, textContent: ui.file.name }); ui.name.replaceChildren(a); }
  };
  const sendFile = (form, input, ui, many, alone) => new Promise((done) => {
    const xhr = new XMLHttpRequest(), started = performance.now(), body = new FormData(form);
    body.set(input.name, ui.file); if (!alone) body.set("title", "");
    form.uploading = xhr;
    xhr.upload.onprogress = (e) => {
      const p = Math.min(100, Math.floor((e.loaded / e.total) * 100)), rate = e.loaded / ((performance.now() - started) / 1000 || 1);
      const left = Math.ceil((e.total - e.loaded) / (rate || 1));
      ui.bar.value = p; ui.percent.textContent = `${p}\u202f%`;
      ui.detail.textContent = `${mb(e.loaded)} de ${mb(e.total)}${p < 100 && left > 1 ? ` · quedan unos ${left} s` : ""}`;
    };
    xhr.upload.onload = () => { ui.bar.removeAttribute("value"); ui.percent.textContent = ""; ui.status.textContent = "Revisando el archivo…"; };
    xhr.onload = () => {
      const next = xhr.getResponseHeader("HX-Redirect");
      if (next && !many) return location.assign(next);
      let r = {};
      try { r = many ? JSON.parse(xhr.responseText) : {}; } catch { r = {}; }
      if (many) { finish(ui, r.ok, r.ok ? "Listo" : r.error || "No se pudo subir. Inténtalo de nuevo.", r.url); return done(r.ok ? r.url : ""); }
      const page = new DOMParser().parseFromString(xhr.responseText, "text/html").querySelector("main"); // error con su mensaje
      if (page) document.querySelector("main").replaceWith(page); else finish(ui, false, "No se pudo subir. Inténtalo de nuevo.");
      done("");
    };
    xhr.onerror = () => { finish(ui, false, "Se perdió la conexión. Revisa tu red."); done(""); };
    xhr.onabort = () => { finish(ui, false, "Cancelado."); done(""); };
    xhr.open("POST", form.action || location.href); xhr.setRequestHeader("HX-Request", "true");
    if (many) xhr.setRequestHeader("Accept", "application/json"); xhr.send(body);
  });
  document.addEventListener("submit", async (event) => {
    const form = event.target.closest("form[data-upload]"), input = form?.querySelector("input[type=file]");
    const files = [...(input?.files || [])];
    if (!form || !files.length || !window.FormData) return; event.preventDefault();
    const $ = (n) => form.querySelector(`[data-upload-${n}]`), max = Number(form.dataset.maxBytes), many = form.hasAttribute("data-upload-many");
    $("list").replaceChildren(); $("summary").textContent = "";
    const queue = files.map((file) => {
      const item = $("item").content.firstElementChild.cloneNode(true), q = (n) => item.querySelector(`[data-${n}]`);
      const ui = { file, item, name: q("name"), percent: q("percent"), bar: q("bar"), status: q("status"), detail: q("detail") };
      ui.name.textContent = file.name; $("list").append(item);
      if (file.size > max) finish(ui, false, `Pesa ${mb(file.size)}; el máximo es ${mb(max)}.`);
      return ui;
    });
    const busy = (on) => {
      $("cancel").hidden = !on; if ($("back")) $("back").hidden = on;
      $("submit").disabled = on; $("submit").setAttribute("aria-busy", String(on));
    };
    form.cancelled = false; $("cancel").onclick = () => { form.cancelled = true; form.uploading?.abort(); };
    busy(true); const urls = [];
    for (const ui of queue) {
      if (ui.item.dataset.state) continue;
      if (form.cancelled) { finish(ui, false, "Cancelado."); continue; }
      ui.status.textContent = "Subiendo…";
      const url = await sendFile(form, input, ui, many, files.length === 1); if (url) urls.push(url);
    }
    busy(false);
    if (!many || !document.contains(form)) return;
    if (files.length === 1 && urls.length === 1) return location.assign(urls[0]);
    $("summary").innerHTML = `Se subieron ${urls.length} de ${files.length}. <a href="${form.dataset.doneUrl}">Ir a la biblioteca</a>`;
    input.value = "";
  });

  document.addEventListener("DOMContentLoaded", () => { syncToggles(); syncCites(); });
})();
