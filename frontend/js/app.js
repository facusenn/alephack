// Demeter — arranque, estado y navegación entre los 3 pasos (Ensayo → Diseño → Informe).
/* global L */
import { api } from "./api.js";
import { createMap } from "./map.js";
import * as ensayo from "./screens/ensayo.js";
import * as diseno from "./screens/diseno.js";
import * as informe from "./screens/informe.js";

const SCREENS = { ensayo, diseno, informe };
const ORDER = ["ensayo", "diseno", "informe"];

const panel = document.getElementById("panel");
const state = {
  map: null,
  field: null,          // GeoJSON FeatureCollection del lote
  fieldSource: null,    // "file" | "user" (DESIGN.md: chips de origen)
  fieldIsDemo: false,
  trialKey: null,
  scenario: null,
  design: null,         // { proposal, strips }
  colorInfo: null,
  screen: null,
};

const ctx = {
  state, api, panel,
  go(screen) { location.hash = `#${screen}`; },
  rerender() { render(); },
  // Cargando: esqueleto + "Calculando…". Error: mensaje + "Reintentar" sin perder lo cargado.
  async withLoading(label, task, retry) {
    const previous = [...panel.childNodes];
    panel.replaceChildren(skeleton(label));
    try {
      return await task();
    } catch (err) {
      panel.replaceChildren(errorBox(err, () => (retry ?? (() => ctx.withLoading(label, task)))(), previous));
      return undefined;
    }
  },
};

function skeleton(label) {
  const div = document.createElement("div");
  div.className = "skeleton";
  div.setAttribute("role", "status");
  div.innerHTML = `<i></i><i></i><i></i><i></i><p class="state-msg">${label}</p>`;
  return div;
}

function errorBox(err, onRetry, previous) {
  const div = document.createElement("div");
  div.innerHTML = `<ul class="alerts"><li class="alert err" role="alert"><b>Error</b><span></span></li></ul>
    <div class="btnrow" style="margin-top:16px"><button type="button" class="btn btn-primary" data-retry>Reintentar</button>
    <button type="button" class="btn btn-ghost" data-back>Volver</button></div>`;
  div.querySelector("span").textContent = err?.message || "Algo falló. Reintentá.";
  div.querySelector("[data-retry]").onclick = onRetry;
  div.querySelector("[data-back]").onclick = () => panel.replaceChildren(...previous);
  return div;
}

function allowed(screen) {
  if (screen === "diseno" || screen === "informe") return Boolean(state.design);
  return true;
}

function updateStepper(current) {
  const idx = ORDER.indexOf(current);
  document.querySelectorAll(".stepper a").forEach((a) => {
    const step = a.dataset.step;
    const i = ORDER.indexOf(step);
    a.classList.toggle("done", i < idx);
    if (step === current) a.setAttribute("aria-current", "step"); else a.removeAttribute("aria-current");
    if (allowed(step)) a.removeAttribute("aria-disabled"); else a.setAttribute("aria-disabled", "true");
  });
}

function render() {
  let screen = location.hash.replace("#", "") || "ensayo";
  if (!SCREENS[screen]) screen = "ensayo";
  if (!allowed(screen)) { history.replaceState(null, "", "#ensayo"); screen = "ensayo"; }
  if (state.screen && state.screen !== screen) SCREENS[state.screen].leave?.(ctx);
  state.screen = screen;
  updateStepper(screen);
  panel.scrollTop = 0;
  SCREENS[screen].enter(ctx);
}

// ?ejemplo=<clave>#diseno precarga lote demo + ensayo de ejemplo (para revisar pantallas y grabar la demo).
async function preload(key) {
  const loaded = await ctx.withLoading("Cargando el ejemplo…", async () => {
    const [field, scenario, design] = await Promise.all([api.loadDemoField(), api.loadScenario(key), api.design(key)]);
    Object.assign(state, { field, fieldSource: "file", fieldIsDemo: true, trialKey: key, scenario, design });
    return true;
  });
  return Boolean(loaded);
}

async function boot() {
  if (typeof L === "undefined") {
    panel.textContent = "No se pudo cargar el mapa (falta frontend/vendor/leaflet).";
    return;
  }
  state.map = createMap(document.getElementById("map"));
  document.getElementById("mode-badge").hidden = api.mode !== "ejemplo";
  const preset = new URLSearchParams(location.search).get("ejemplo");
  if (preset && !(await preload(preset))) return;
  window.addEventListener("hashchange", render);
  render();
}

boot();
